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

Die bestehende `files`-Suite führt nacheinander `calendar-files`,
`calendar-detached-files` und `calendar-detached-files-repeat` aus. Die beiden
neuen Stufen benutzen unveränderte produktive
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

Zwei vollständige Export-/Wiederimportrunden in getrennten, jeweils kalt
gestarteten Stufen prüfen:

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

Die Wiederholungsstufe liest ausschließlich den tatsächlich zurückgelesenen
ersten Export. Vor Appstart oder Provideränderung verlangt sie den erfolgreichen
Stufenbeleg, das vollständig bereinigte erste Receipt und passende tatsächliche
Dateibytes. Beide Belege sind an denselben Projektionshash und eine neue,
32-stellige Laufkennung des Sitzungsbesitzers gebunden. Dateiname, Länge,
SHA-256, Mengen und feste Instanz-UIDs werden strikt geprüft; der unabhängige
Wire-Prüfer läuft erneut auf den aktuellen Bytes. Nach Anlage der Testdatei
muss der Provider genau dieselben Bytes zurückgeben. Fünf zusätzliche
JVM-Testgruppen prüfen erfolgreiche und abgewiesene Übergaben. Eine isolierte
Wiederholungsstufe darf keinen alten Beleg aus einem anderen Lauf übernehmen.

## Ausführung und Belege

Den vorhandenen Workflow `Organizer 2.0.30 port candidates` auf dem gewünschten
Quellzweig mit `target=tablet-components` und `component=files` starten.
Er verwendet den vollständigen bestehenden APK-Baugate sowie API 34,
`google_apis`, x86_64 und KVM. Die gewohnte Begrenzung auf 6 GiB und zwei CPUs,
die Ressourcenleases, 600 Sekunden je nativer Sitzung und 120 Sekunden je Stage
bleiben erhalten. Jede neue Stufe muss ihren eigenen erfolgreichen Beleg mit
passendem Namen, Projektionshash, Laufkennung und Instrumentierungscode liefern.
Ein fehlender, falscher, fehlgeschlagener, veralteter oder zeitüberschrittener Beleg darf
nicht als Erfolg der Dateisuite gelten.

Der Lauf sichert neben den bisherigen Build-/Quell-/APK-Nachweisen:

- `calendar-detached-files.json`: Gesamtergebnis, API, WebView und Projektionshash;
- `calendar-detached-files-receipt.json`: eingelesene Dateien, SHA-256,
  Datensatzmengen, Instanzkennungen, unabhängige Wire-Prüfung und Cleanup;
- `calendar-detached-files-repeat.json` und entsprechendes `-receipt.json`:
  zweite Dateigeneration mit geprüfter Übergabe aus der ersten Stufe;
- die synthetische Eingabe und beide tatsächlich zurückgelesenen ICS-Exporte;
- die bestehenden Laufzeit-/Prozess-/Fehlerprotokolle der nativen Sitzung.

## Aktueller Prüfstatus

68 Hosttests der Sitzungssteuerung einschließlich der neuen negativen
Belegfälle sowie 24 Quell-/Suiteprüfungen sind bestanden. Patch-Anwendung,
Reverse-Check und `git diff --check` sind bestanden. Der reguläre Lauf
[48960152853](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48960152853)
auf `568b00f728f92e0cd5662b9d34fb2a734d49d721` bestand 438 JVM-Tests,
APK-Bau, Berechtigungsprüfung und die bestehende native `calendar-files`-Stufe.
Auch alle sechs Varianten, beide Dateirunden und das erneute Laden bestanden;
der noch gemeinsame 120-Sekunden-Rahmen endete jedoch während der Bereinigung.
Dieser Lauf ist daher ausdrücklich keine erfolgreiche Gesamtabnahme.
Die vorliegende Aufteilung erhält beide Runden samt tatsächlicher Dateikette
und sämtliche bestehenden Zeitgrenzen. Ihr neuer APK-/Emulatornachweis steht
noch aus.

Dies ist eine gezielte Prüfung mit einem synthetischen Android-Dateianbieter.
Eine erfolgreiche Debug-Emulatorprüfung gibt keine signierte Produktions-APK frei
und ersetzt keine Abnahme weiterer physischer Geräte oder externer Dateianbieter.
