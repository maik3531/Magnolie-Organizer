# Native Tablet-Dateiprüfung für ICS #947

## Quellstand und Voraussetzung

Issue: <https://github.com/maik3531/Magnolie-Organizer/issues/947>

Die Erweiterung baut auf `1e015f5cb9d02a2902d8873c2d406e9e813ad2e9` auf.
Der kumulative Produktpatch aus `f582e03db36403ba83a7b86c9f6fc6f73fc3cf7d`,
`patches/review-947-tablet-20261212/947-roundtrip-current.patch`, hat SHA-256
`1be625a1cac0b7d54334fa0b6fbe0ce27174936616851ca606eb7610d7cd9126`.
Er ist auf dieser Basis unverändert vorwärts und rückwärts anwendbar.
Die vorliegende Quellfassung enthält ihn; ältere #947-Patches nicht nochmals
anwenden. Die 434 bisherigen Gradle-JVM-Tests gehören zu diesem früheren
Prüfnachweis und sind keine Android-Dateiabnahme.

## Nativer Vertrag

Die bestehende `files`-Suite führt nacheinander `calendar-files` und
`calendar-detached-files` aus. Die zweite Stage benutzt unveränderte produktive
`ACTION_OPEN_DOCUMENT`-/`ACTION_CREATE_DOCUMENT`-Wege, Android DocumentsUI und
den separat installierten synthetischen `DocumentsProvider`. Der Produktcode
liest/schreibt dabei echte `content://`-Streams. Fixture-Anlage und unabhängiges
Dateirücklesen erfolgen über den bestehenden Testprovider; sie ersetzen den
produktiven Import-/Exportpfad nicht.

Die Fixture enthält drei Markerschreibweisen in jeweils zwei
Komponentenreihenfolgen. Jede der sechs Serien hat eine eigene externe UID:

| Rolle | Startdatum | Ursprünglicher Slot | Zusätzliche Anforderung |
| --- | --- | --- | --- |
| Jahresmaster | 05.12.2026 | – | alleiniger Träger der Jahresregel |
| Verschobene Instanz | 07.12.2027 | 05.12.2027 | Unicode-Notiz, Alarm, unbekannter Parameter |
| Abgesagte Instanz | 05.12.2028 | 05.12.2028 | `STATUS:CANCELLED` |

Ein unabhängiger Geburtstag am 29. Februar bleibt im Jahrestagsbereich.
Alle 18 Serienobjekte müssen im Terminbereich bleiben. Die genaue interne
UID-Menge wird gegen feste Goldwerte geprüft; die äußeren UID-/RECURRENCE-ID-
Paare bleiben in jeder exportierten Datei erhalten. Lokale Buch-IDs dürfen bei
einem frischen Import neu entstehen, müssen aber innerhalb desselben Buchs
eindeutig sein und durch Export sowie erneutes Laden unverändert bleiben.

Vor jedem Wiederimport wird über den tatsächlichen JSON-Dateipicker eine
leere synthetische Kalenderbaseline wiederhergestellt. Damit können vorhandene
Datensätze einen verlorenen Export nicht verdecken. Eine neue Seitengeneration,
native Bereitschaft und Save-ACK müssen eintreten. Der Restore erzeugt bewusst
neue, an drei Stellen konsistente Sync-Epochen und setzt den additiven,
löschungsfreien Erstabgleich. Diese erlaubte Änderung wird ausdrücklich geprüft.
Die fachlichen Daten und regionalen Einstellungen müssen mit der Baseline
übereinstimmen. Das ursprüngliche synthetische Testbuch wird am Ende hinsichtlich
seiner Datensätze wiederhergestellt; eine bytegleiche Sync-Autorität wird nicht
behauptet.

Zwei vollständige Export-/Wiederimportrunden prüfen:

- die exakten Mengen 18 Termine, keine Aufgaben und zunächst einen Jahrestag;
- nach dem ausdrücklich gewählten Termine-Export keine mitexportierte Jahreskontrolle;
- tatsächliche Quellbindung aller gespeicherten Zeilen an den neu gewählten Dateinamen;
- den identischen Live-/Vault-Inhalt nach dem nativen Speichern;
- genau sechs Master-Jahresregeln, zwölf RECURRENCE-ID-Instanzen und zwölf EXDATE-Slots;
- Datumswerte, Absagen, Unicode-Notizen, vollständige Alarme und unbekannte Parameter;
- vollständige UTF-8-/CRLF-Dateien mit korrekter Zeilenfaltung;
- ausbleibende Export-Erfolgsmeldung vor der Zielauswahl;
- unveränderte gespeicherte Daten nach dem Export und erneutem Laden;
- Wiederherstellung der ursprünglichen Datensätze und Entfernen der eigenen Testdateien.

Der Wire-Prüfer entfaltet und untersucht die tatsächlichen Dateien unabhängig
von `ICalendarImport` und `ICalendarExport`. Der Produktdecoder wird zusätzlich
auf den exportierten Bytes ausgeführt. Vier reguläre JVM-Tests prüfen die
Fixture, zwei temporäre Dateirunden und das Zurückweisen von elf beschädigten
Wire-Varianten sowie sechs beschädigten Buchvarianten. Diese Hosttests sind
keine nativen SAF-Belege.

## Ausführung und Belege

Den vorhandenen Workflow `Organizer 2.0.30 port candidates` auf dem gewünschten
Quellzweig mit `target=tablet-components` und `component=files` starten.
Er verwendet den vollständigen bestehenden APK-Baugate sowie API 34,
`google_apis`, x86_64 und KVM. Die gewohnte Begrenzung auf 6 GiB und zwei CPUs,
die Ressourcenleases, 600 Sekunden je nativer Sitzung und 120 Sekunden je Stage
bleiben erhalten. Die neue Stage muss ihren eigenen erfolgreichen Beleg mit
passendem Namen, Projektionshash und Instrumentierungscode liefern. Ein fehlender,
falscher, fehlgeschlagener, veralteter oder zeitüberschrittener Zweitbeleg darf
nicht als Erfolg der Dateisuite gelten.

Der Lauf sichert neben den bisherigen Build-/Quell-/APK-Nachweisen:

- `calendar-detached-files.json`: Gesamtergebnis, API, WebView und Projektionshash;
- `calendar-detached-files-receipt.json`: eingelesene Dateien, SHA-256,
  Datensatzmengen, Instanzkennungen, unabhängige Wire-Prüfung und Cleanup;
- die synthetische Eingabe und beide tatsächlich zurückgelesenen ICS-Exporte;
- die bestehenden Laufzeit-/Prozess-/Fehlerprotokolle der nativen Sitzung.

## Aktueller Prüfstatus

63 Hosttests der Sitzungssteuerung einschließlich der neuen negativen
Belegfälle sind bestanden. Patch-Anwendung, Reverse-Check und `git diff --check`
sind bestanden. Kotlin-/APK-Kompilierung und native Ausführung der neuen Stage
werden im anschließenden regulären Lauf gesondert nachgewiesen.

Dies ist eine gezielte Prüfung mit einem synthetischen Android-Dateianbieter.
Eine erfolgreiche Debug-Emulatorprüfung gibt keine signierte Produktions-APK frei
und ersetzt keine Abnahme weiterer physischer Geräte oder externer Dateianbieter.
