# Issue #947 – Abgetrennte Serientermine im ICS-Datei-Roundtrip

Stand: 7. Dezember 2026. Zugeordnetes [Issue #947](https://github.com/maik3531/Magnolie-Organizer/issues/947).

## Übernahme

- Basis: `main` / `e002438e3594f0102c76f7ca9370ab6602b55584`.
- Geprüfter Quellcommit: [`0fa697ee3e93a6466f953104295facc9e675251c`](https://github.com/maik3531/Magnolie-Organizer/commit/0fa697ee3e93a6466f953104295facc9e675251c).
- Arbeitszweig: `work/issue-947-detached-file-roundtrip`.
- [Vollständiger Patch](947-detached-file-roundtrip.patch), [Quellbindung und Ergebnisse](947-binding.json).
- [Tatsächliche Testausgaben](947-test-results.txt), [Windows-Gegenprobe vor der Korrektur](947-windows-before.json).

Der Gesamtpatch enthält den bisherigen Linux-/Mac-/Tablet-Schutz aus
`14d847d82802035b0269a7bb1661d83138e16200`, die erweiterten Tests und den
zusätzlich nachgewiesenen Windows-Fix. Er ersetzt den bisherigen Einzelpatch;
nicht zusätzlich auf dessen bereits angewendete Hunks auftragen. Die
Arbeitsstandsnotiz ist ebenfalls enthalten. Auf der genannten sauberen Basis:

```bash
git apply --check 947-detached-file-roundtrip.patch
git apply 947-detached-file-roundtrip.patch
```

Der Kandidat wurde als Patch bereitgestellt. Aus den hier dokumentierten
Quelltests folgt keine Veröffentlichung oder Abnahme installierter Pakete.

## Fehlender Dateifall und neue Prüfaussagen

Die bisherige Importmatrix prüfte einzelne Ereignisse und Rohfelder. Sie
prüfte keine gemeinsame Datei mit einem ausdrücklich markierten Jahresmaster
und abgetrennten Instanzen. Die neue synthetische Fixture enthält drei
ganztägige VEVENTs mit derselben externen UID:

| Bestandteil | Ursprünglicher Slot | Tatsächlicher Termin bzw. Status |
| --- | --- | --- |
| Master mit `RRULE:FREQ=YEARLY` | 05.12.2026 und jährlich danach | Kein EXDATE in der Quelldatei |
| Verschobene Instanz | `RECURRENCE-ID;VALUE=DATE:20271205` | 07.12.2027, mit Unicode-Notiz und Alarm |
| Abgesagte Instanz | `RECURRENCE-ID;VALUE=DATE:20281205` | `STATUS:CANCELLED` |

Der fehlende EXDATE am Ausgangsmaster ist absichtlich gewählt: Die zugehörigen
Instanzen müssen bereits verhindern, dass die Serie in den Jahrestagsbereich
zerlegt wird. Der Import ergänzt genau die Ausschlüsse für die beiden
ursprünglichen Slots; ein zweiter Roundtrip darf keine weiteren hinzufügen.

Linux, Windows, Tablet und die vorbereiteten Mac-XCTests prüfen Dateiimport,
Export in eine neue bzw. atomar ersetzte ICS-Datei und erneuten Dateiimport.
Jeder Fall enthält zwei vollständige Export-/Importzyklen. Drei unterstützte
Magnolie-Markerschreibweisen und beide Reihenfolgen – Master vor beziehungsweise
nach den Ausnahmen – sind abgedeckt. Geprüft werden insbesondere:

- Drei Termin-Datensätze; keine zu Jahresereignissen umgedeuteten Instanzen.
- Gemeinsame externe UID, getrennte und stabile interne Instanzidentitäten.
- Exakter Erhalt von RECURRENCE-ID, DTSTART/DTEND, Absagestatus und Jahrestagsmarkern.
- Genau eine Jahresregel am Master; keine neue RRULE an einer Ausnahme.
- Genau die zwei benötigten EXDATEs, ohne Anhäufung nach erneutem Import.
- Unicode-Notiz, VALARM und unbekannte parametrisierte Eigenschaften bleiben erhalten.
- Keine interne Instanz-UID anstelle der externen Serien-UID im Export.

Die tatsächlichen Linux- und Windows-Serienprojektionen ergeben im geprüften
Zeitraum genau den 05.12.2026, 07.12.2027 und 05.12.2029. Der ursprüngliche
05.12.2027 und der abgesagte 05.12.2028 erscheinen nicht zusätzlich.
Linux prüft außerdem Varianten mit RDATE und weiterem EXDATE. Ein gemischter
Dateifall hält unabhängige Jahresereignisse, Marker-only-Legacy und eine reine
ANNIVERSARY-Kategorie auseinander; beide Exportbereiche werden danach erneut
als Dateien geprüft. Windows enthält zusätzlich einen unabhängigen Jahrestag
in derselben Datei und speichert die Termin-Datensätze zwischen Import und
Export über den tatsächlichen `AtomicStore`.

Die kanonische Fixture liegt im Linux-Prüfordner. Windows enthält eine
bytegleiche Kopie in `tests/fixtures`, damit auch sein eigenständiges
Quellarchiv prüfbar bleibt. Mac und Tablet verwenden die kanonische Datei.
Fixture-SHA256: `bd433aa2f57ce13883d83b789f54d86fc510a65c7a882b2ea774727478e93e5a`.

## Zusätzlich bestätigter Windows-Fehler

Der tatsächliche Windows-C#-Codec auf der unveränderten Basis importierte in
allen sechs Marker-/Reihenfolgefällen zwei Termine und einen Jahrestag. Hier
war der Master falsch einsortiert; seine beiden Ausnahmen blieben Termine.
Der bisherige Schutz gegen einzelne RDATE/EXDATE/EXRULE/RECURRENCE-ID-Felder
erfasste diesen Zusammenhang nicht.

`ExchangeCodec.ParseIcs` ermittelt die UIDs abgetrennter Instanzen jetzt bei
vorhandener RECURRENCE-ID unabhängig von Nextcloud-Markern oder
`BYMONTHDAY=-1`. Die bestehende Entscheidung `allowAnniversary` bleibt an die
konkrete UID gebunden. Unabhängige Jahrestage werden dadurch nicht gesperrt.
Dies aktualisiert die frühere Windows-Einschätzung im Issue anhand eines
tatsächlich ausgeführten Dateitests; der Nextcloud-BDAY-Schutz wird erhalten.

## Tatsächlich ausgeführte Prüfungen

| Prüfung | Ergebnis |
| --- | --- |
| Neue Linux-Dateifälle mit unverändertem Basisimporter | 13 erwartete Fehlschläge; abgetrennte Instanzen werden zu Jahrestagen |
| Linux: native Importregressionen, Nextcloud-ICS-Geburtstage, Serienintegration | **126 bestanden**, 0 Fehler/Skips, darunter alle 13 neuen Fälle |
| Bestehender Linux-Import-/Exportvertrag mit erweiterter Klassifikationsmatrix | **40 Prüfaussagen bestanden** |
| Tablet: vollständige `ICalendarImportTest` und `ICalendarExportTest` am echten Kotlin/JVM-Produktcode | **32 bestanden**, 0 Fehler/Skips |
| Neuer Tablet-Dateitest mit unverändertem Basisimporter | Erwartet fehlgeschlagen: 0 Jahrestage erwartet, 2 erhalten |
| Windows-C#-Build von CoreTests und NativeImportProbe | **0 Warnungen, 0 Fehler** |
| Neue Windows-Gruppe `#947` | **1/1 Gruppe bestanden**, intern sechs Marker-/Reihenfolgevarianten |
| Vorhandene Windows-Gruppen `Nextcloud ICS birthdays` | **3/3 Gruppen bestanden**, einschließlich bearbeiteter letzter-Februar-Regel und detached Reimport |
| Mac-Kalenderprüfer: Python-Vorbereitung einschließlich neuer Fixture | **60 Referenzfälle vorbereitet**; neue Fixture 3 Termine/0 Jahrestage, semantisch identischer Referenz-Roundtrip |
| Neuer Mac-XCTest / vollständige Swift-Kompilierung | **Nicht ausgeführt**: keine Apple-/Swift-Laufzeit in diesem Prüfhost |
| Git-Whitespace, Patchanwendung auf unveränderter Basis, Quellen-/Fixturebindung | Bestanden; Einzelwerte in `947-binding.json` |

Laufzeiten der finalen gezielten Prüfungen: Linux 126 Tests 1,69 s;
Tablet 32 Tests 2,865 s; Windows neue Gruppe 0,39 s,
vorhandene Providergruppen 0,32 s; abschließender C#-Build 22,10 s.
Die Zeiten gelten für diesen Prüfhost und sind keine Produkt-Benchmarks.

Werkzeuge: Python 3.12.16 / pytest 9.2.0; Kotlin 2.4.21,
ThreeTenBP 1.7.5, JSON-java 20240303, JUnit 4.13.2, Java 21.0.13.1;
.NET SDK 8.0.428 / Runtime 8.0.34. Für Kotlin wurden die vollständigen
vorhandenen Kalender-Produktquellen kompiliert. Es wurden weder Parserlogik
nachgebildet noch nur ausgeschnittene Prädikate geprüft. Der Windows-Test
verwendet den bestehenden CoreTests-/NativeImportProbe-Bauweg. Kotlin- und
C#-Ausführung fanden unter Linux statt.

## Wiederholbare reguläre Prüfbefehle

Linux, aus dem Repository-Hauptverzeichnis:

```bash
python3 -m pytest -q \
  magnolie-organizer/pruefungen/test_native_import_regressions.py \
  magnolie-organizer/pruefungen/test_nextcloud_ics_birthdays.py \
  magnolie-organizer/pruefungen/test_recurrence_integration.py
python3 magnolie-organizer/pruefungen/test_import_export_vertrag.py
```

Windows-C#-Quellprüfung, aus `magnolie-organizer-windows`:

```bash
dotnet build tests/native-import/NativeImportProbe.csproj -c Release
dotnet tests/bin/Release/net8.0/CoreTests.dll '#947'
dotnet tests/bin/Release/net8.0/CoreTests.dll 'Nextcloud ICS birthdays'
```

Tablet in der regulären vorbereiteten Android-Bauumgebung, aus
`Magnolie-Organizer-Android-Tablet-Beta`:

```bash
./gradlew :app:testDebugUnitTest \
  --tests io.gitlab.maik3531.magnolietabletbeta.ICalendarImportTest \
  --tests io.gitlab.maik3531.magnolietabletbeta.ICalendarExportTest
```

Dieser Gradle-Befehl ist der reguläre Wiedereinstieg; hier wurde der oben
ausgewiesene direkte Kotlin/JVM-Quelllauf ausgeführt, kein Android-Bau.
Die Quellen-/Abhängigkeitshashes des tatsächlich ausgeführten JVM-Laufs sind
zusammen mit den Kommandos in `947-tablet-jvm-evidence.json` gebunden.

Mac in einer vorbereiteten nativen Umgebung, aus dem Repository-Hauptverzeichnis:

```bash
swift test --package-path Magnolie-Organizer-macOS-Beta --filter ICalendarImportTests
python3 Magnolie-Organizer-macOS-Beta/tools/check_calendar.py --swift /usr/bin/swift
```

Die neue Fixture ist auch im vorhandenen vollständigen Mac-Kalendergate
registriert. Dessen tatsächliche Swift-Ausführung bleibt der konkrete nächste
Prüfschritt. GUI-/Dateidialog-, SAF-, installierte Paket- und Geräteabnahmen
sind hier nicht enthalten. #569 bleibt separat; private Originalkalender oder
Lotus-LCS-Daten wurden nicht verwendet.
