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

Dieser Vertrag gehört selbst zu den gebundenen Android-Projektionsinputs.
Der spätere Abschlussbericht mit den tatsächlich ausgeführten Laufnummern,
Prüfsummen und Rohbelegen wird deshalb getrennt unter
`patches/review-947-native-20261212/` gesichert und im aktuellen Arbeitsstand
verlinkt. Die nachfolgenden Entwicklungsbelege nennen jeweils ihren eigenen
geprüften Quellstand; sie werden nicht auf einen späteren Kandidaten umetikettiert.

## Nativer Vertrag

Die bestehende `files`-Suite führt nacheinander `calendar-files`,
`calendar-detached-files`, `calendar-detached-files-repeat` und
`calendar-detached-files-reimport` aus. Die drei neuen Stufen benutzen unveränderte produktive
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

Vor jedem der drei kalten Appstarts richtet ausschließlich die Instrumentierung
eine leere synthetische Kalenderfixture ein. Sie sichert zuerst den vorhandenen
nativen Buch-Envelope, verlangt bereits ausgeschaltete Erinnerungsfreigaben und
leert in einer tiefen Kopie nur Termine, Aufgaben, Jahrestage und Importquellen.
Der bestehende native `Vault.write`-Pfad schreibt diese Fixture atomar; ein
vollständiges Rücklesen muss exakt passen. Kein erwarteter Importdatensatz wird
vorbefüllt. Nach dem normalen Appstart mit echtem Save-ACK müssen Live- und
Vault-Buch übereinstimmen, alle vier Kalenderbereiche leer und die übrigen
Sammlungen sowie regionalen Einstellungen erhalten sein. Erst danach beginnt
der tatsächliche ICS-Import. So können vorhandene Datensätze einen verlorenen
Export nicht verdecken. Fixtureeinrichtung und Appstart bleiben vollständig
innerhalb derselben 120-Sekunden-Stufengrenze.

Die abschließende Wiederherstellung des ursprünglichen synthetischen Testbuchs
verwendet in jeder Stufe weiterhin den echten JSON-Dateipicker. Eine neue
Seitengeneration, native Bereitschaft und Save-ACK müssen eintreten. Dieser
Restore erzeugt bewusst neue, an drei Stellen konsistente Sync-Epochen und
setzt den additiven, löschungsfreien Erstabgleich. Diese erlaubte Änderung wird
ausdrücklich geprüft. Die ursprünglichen fachlichen Daten und regionalen
Einstellungen müssen wiederhergestellt werden; eine bytegleiche Sync-Autorität
wird nicht behauptet.

Der ältere Kontrollimport speichert Aufgabe und Jahrestag zunächst mit wenigen
Feldern. Der normale Seitenstart nach einem JSON-Restore ergänzt beim bekannten
Kontrolltask genau 13 fehlende Standardfelder und beim Kontrolljahrestag zwei.
Die unabhängige Erwartung ergänzt ausschließlich diese bekannten Defaults in
einer tiefen Kopie: Aufgaben-Zeitstempel aus dem unveränderten ursprünglichen
`geaendert`, leere Listen und Zeichenketten sowie zwei numerische Nullen; beim Jahrestag
`akzentFarbe` und `kontaktId` als leere Zeichenketten. Beide Kontrollzeilen müssen
an denselben validierten Legacy-Fixturetoken, die genaue Quelle und die bekannten
fachlichen Werte gebunden sein. Bereits vorhandene widersprüchliche Werte werden
abgewiesen. Die tatsächlich wiederhergestellte Originaldatei bleibt unverändert.
Der Vergleich lässt keine anderen Feldänderungen zu und verwendet weder den
produktiven Normalisierer noch den Restore-Transform zur Erwartungsberechnung.
Vier JVM-Testmethoden prüfen den exakten Ergänzungssatz, Idempotenz, Tiefkopie,
erhaltene Identitäten und große Zahlen sowie falsche Kontrollen und widersprüchliche
Defaults. Jede Phase sichert außerdem den begrenzten vollständigen Vergleich der
synthetischen ursprünglichen, erwarteten und tatsächlich wiederhergestellten
Sammlungen in `*-restore-comparison.json`.

Zwei vollständige Export-/Wiederimportrunden sind auf drei jeweils kalt
gestartete Stufen verteilt:

| Stufe | Tatsächliche Dateioperationen |
| --- | --- |
| `calendar-detached-files` | Originalfixture importieren, ersten Export schreiben und unabhängig prüfen |
| `calendar-detached-files-repeat` | tatsächlichen ersten Export importieren, zweiten Export schreiben und prüfen |
| `calendar-detached-files-reimport` | tatsächlichen zweiten Export importieren, Buch erneut laden und IDs vergleichen |

Die Kette enthält drei echte ICS-Importe und zwei echte ICS-Exporte. Die vorher
zusätzlich wiederholte Einlesung des ersten Exports entfällt; beide vollständigen
Export-/Wiederimportübergänge bleiben Pflicht. Alle drei Stufen prüfen:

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
auf den exportierten Bytes ausgeführt. Reguläre JVM-Tests prüfen die
Fixtureeinrichtung, zwei temporäre Dateirunden und das Zurückweisen von elf beschädigten
Wire-Varianten sowie sechs beschädigten Buchvarianten. Diese Hosttests sind
keine nativen SAF-Belege.

Jede Folgestufe liest ausschließlich die tatsächlich zurückgelesenen
Vorgängerexporte. Vor Appstart, Vault- oder Provideränderung verlangt sie die
gesamte erfolgreiche Vorgängerkette: generische Stufenbelege, vollständig
bereinigte Receipts und passende tatsächliche Dateibytes. Die Receipts verwenden
Schema 2 mit eindeutigem Phasenindex. Beide exportierenden Vorgängerphasen
müssen an denselben Projektionshash, dieselbe neue 32-stellige Sitzungskennung
und denselben Fixturetoken gebunden sein. Dateiname, Länge, SHA-256, Mengen und
feste Instanz-UIDs werden strikt geprüft; der unabhängige Wire-Prüfer läuft
nochmals auf jedem aktuellen Vorgängerexport. Nach Anlage der Testdatei muss
der Provider genau dieselben Bytes zurückgeben. Die Checkpoint-JVM-Tests prüfen
erfolgreiche und abgewiesene Übergaben für beide exportierenden Phasen. Eine
isolierte Folgestufe darf keinen alten Beleg aus einem anderen Lauf übernehmen.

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

Für die API34-Dateisuite wird vor dem ersten Tastenevent und erneut nach den
APK-Installationen zusätzlich die tatsächliche Android-Startbereitschaft
geprüft. `am wait-for-broadcast-idle --flush-broadcast-loopers` muss erfolgreich
mit `All broadcast queues are idle!` enden. Der zuvor lesend ermittelte
HOME-Launcher muss anschließend in zwei aufeinanderfolgenden Proben ein
aktives, gleiches InputDispatcher-Fenster und einen erfolgreichen Fokusauftrag
besitzen. Ein bloßes Boot-Flag, ein App-Eintrag ohne Eingabefenster oder ein
ANR-Titel mit passendem Paketnamen genügt nicht. Beide Barrieren verwenden
ausschließlich die Restzeit derselben beim Emulatorstart gebildeten
180-Sekunden-Frist. Die Organizer-App wird dabei nicht vorgewärmt; die
120-Sekunden-Stufengrenze bleibt vollständig erhalten. API26 und andere Suites
behalten ihren bisherigen Ablauf. Beide Barrieren sind im Lauf 48966201545
auf `365e91870e5d96075b6d2a2930a5b4bf2df581c9` nativ bestanden; die Restbudgets
bestätigen dieselbe ursprüngliche Bootdeadline. Neun neue Hosttests der Bootbarriere prüfen
Erfolgsmarker, HOME-Komponenten, gültigen beziehungsweise unzulässigen Fokus,
die Reihenfolge beider Barrieren und das unverändert gemeinsame Restbudget.

Die verwendeten Shell- und Fokusformate sind gegen die öffentlichen
AOSP-Quellen von Android 14 geprüft: [ActivityManagerService](https://android.googlesource.com/platform/frameworks/base/+/refs/tags/android-14.0.0_r1/services/core/java/com/android/server/am/ActivityManagerService.java),
[PackageManagerShellCommand](https://android.googlesource.com/platform/frameworks/base/+/refs/tags/android-14.0.0_r1/services/core/java/com/android/server/pm/PackageManagerShellCommand.java)
und [FocusResolver](https://android.googlesource.com/platform/frameworks/native/+/refs/tags/android-14.0.0_r1/services/inputflinger/dispatcher/FocusResolver.cpp).

Der Lauf sichert neben den bisherigen Build-/Quell-/APK-Nachweisen:

- `calendar-detached-files.json`: Gesamtergebnis, API, WebView und Projektionshash;
- `calendar-detached-files-receipt.json`: eingelesene Dateien, SHA-256,
  Datensatzmengen, Instanzkennungen, unabhängige Wire-Prüfung und Cleanup;
- `calendar-detached-files-repeat.json` und entsprechendes `-receipt.json`:
  zweite Dateigeneration mit geprüftem Wiederimport aus der ersten Stufe;
- `calendar-detached-files-reimport.json` und entsprechendes `-receipt.json`:
  abschließender zweiter Wiederimport mit Reload und vollständiger Bereinigung;
- die synthetische Eingabe und beide tatsächlich zurückgelesenen ICS-Exporte;
- drei `*-restore-comparison.json` mit ursprünglichen, erwarteten und tatsächlich
  wiederhergestellten synthetischen Sammlungen;
- phasenbezogene `*-import-observation.json` mit bis zu 16 Zustandswechseln,
  maximal 262.144 Bytes und gehashten nativen Session-/Revisionskennungen;
  bei einem Importfehler außerdem UI-Dump und Screenshot vor dem Originalrestore;
- die bestehenden Laufzeit-/Prozess-/Fehlerprotokolle der nativen Sitzung.

## Entwicklungsbelege bis einschließlich 9e4ea887

77 Hosttests der Sitzungssteuerung einschließlich der neuen negativen
Belegfälle sowie 24 Quell-/Suiteprüfungen sind bestanden. Patch-Anwendung,
Reverse-Check und `git diff --check` sind bestanden. Der reguläre Lauf
[48960152853](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48960152853)
auf `568b00f728f92e0cd5662b9d34fb2a734d49d721` bestand 438 JVM-Tests,
APK-Bau, Berechtigungsprüfung und die bestehende native `calendar-files`-Stufe.
Auch alle sechs Varianten, beide Dateirunden und das erneute Laden bestanden;
der noch gemeinsame 120-Sekunden-Rahmen endete jedoch während der Bereinigung.
Dieser Lauf ist daher ausdrücklich keine erfolgreiche Gesamtabnahme.
Die vorliegende Aufteilung erhält beide Runden samt tatsächlicher Dateikette
und sämtliche bestehenden Zeitgrenzen. Der [erste Versuch von Lauf 48962083385](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48962083385/job/150593389962)
auf `b73c2a2c81c015a8d14557c85b42aa09fb29d8eb` bestand alle 443 JVM-Tests
in 51 XML-Suites ohne Fehler oder Auslassungen, einschließlich der fünf neuen
Checkpoint-Testgruppen. Beide APKs und der Paketvertrag bestanden ebenfalls.
Der native Teil scheiterte vor den neuen Phasen an einem bereits vor
Instrumentierungsstart protokollierten ANR des externen Pixel Launchers.
Screenshot und Accessibility-Hierarchie zeigen dessen Systemdialog über dem
bereits geöffneten DocumentsUI-Picker. Deshalb wurde derselbe unveränderte Job
einmal in einer frischen Emulatorinstanz wiederholt. Auch dieser zweite
Versuch ist keine native Gesamtabnahme: Alle vier Fachprüfungen der älteren
Dateistufe wurden im Fortschrittsbeleg erreicht, aber nach 12,171 Sekunden
vorgelagerter Instrumentierungsstartzeit und 109,939 Sekunden interner
Prüfdauer fehlte beim äußeren 120-Sekunden-Abbruch die finale Stufenquittung.
GMS-ANRs und starke CPU-Drosselung sind in den Originalbelegen dokumentiert.
Die neuen Detached-Stufen wurden in beiden Versuchen noch nicht erreicht.

Der folgende [Lauf 48966201545](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48966201545)
auf `365e91870e5d96075b6d2a2930a5b4bf2df581c9` bestand erneut 443 JVM-Tests,
beide APK-Gates, beide neuen Bootbarrieren und die gesamte ältere Dateistufe
(88.105 ms native Methodenzeit, 91,977 Sekunden Hostdauer). Die erste
Detached-Phase importierte alle sechs Varianten und schrieb bereits einen
vollständig geprüften echten Export: 7.271 Bytes, 18 VEVENTs, sechs Serien,
zwölf RECURRENCE-IDs und zwölf EXDATEs. Die äußere Deadline trat während der
anschließenden zweiten JSON-Baseline-Wiederherstellung ein. Receipt blieb
`completed=false`; Wiederimport und fachliche Bereinigung sind nicht belegt.
Kein ANR oder FATAL wurde im gesicherten Logcat gefunden. Dieser Befund begründet
die jetzige Aufteilung in drei Phasen und die vor dem kalten Appstart gesetzte
leere Fixture. Die neue Fassung wartet noch auf ihren vollständigen nativen Lauf.

Der anschließende [Lauf 48969024112](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48969024112)
auf `9881bad21e58baaa88b0cbb78a8f126c112f008b` bestand 445 JVM-Testfälle
in 51 XML-Suites ohne Fehler oder Auslassungen, beide APK-Gates, beide
Bootbarrieren und die ältere Dateistufe (40,998 Sekunden Hostdauer). Die erste
neue Phase bestand den echten Import und EX1-Export; sie scheiterte nach insgesamt
58,504 Sekunden beim strikten Aufgabenvergleich der Originalwiederherstellung.
Die verifizierten tatsächlichen APK-Webassets erklären die fehlenden 13 Aufgaben-
und zwei Jahrestagsdefaults. Der vorbereitete zusätzliche JS-Hostprobe konnte
wegen eines fehlenden Browserbinary nicht starten und ist kein dynamischer
Prüfnachweis. Die vorliegende enge Erwartungskorrektur und vier neuen JVM-Tests
warten noch auf den regulären vollständigen JVM-/Android-Lauf. Die unvollständige
Quittung aus 48969024112 bleibt ausdrücklich ein fehlgeschlagener Gesamtbeleg.

Im folgenden [Lauf 48971561167](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48971561167)
auf `9e4ea88751be7fda735ac6c5a5e999ba30989dec` bestehen alle 449 tatsächlichen
JVM-Fälle in 51 XML-Suites ohne Fehler oder Auslassungen: 434 bestehende, zehn
Fixture- und fünf Checkpoint-Fälle. Beide APK-Gates und Bootbarrieren sowie die
ältere Dateistufe und Phase 1 bestehen. Die nativen Originalvergleiche bestätigen
die genaue Erwartung: Phase 1 ergänzt ausschließlich die 13+2 bekannten Defaults;
kein vorhandener Wert ändert sich, und `actual == expected` auch im strikten
Typvergleich. Phase-1-`actual` ist exakt Phase-2-`original`; in Phase 2 sind
`original == expected == actual` ohne weitere Ergänzungen.

Phase 2 erreicht nach validierter EX1-Übergabe und bestätigter leerer Kalenderbasis
die Live-Quellquittung jedoch nicht (`Timeout: detached ICS source merged by the
native file result`). Das ist keine Überschreitung der äußeren 120-Sekunden-Grenze:
Hostzeiten sind 57,440 / 76,786 / 69,203 Sekunden für die drei erreichten Stufen.
Originalrestore und Providerbereinigung bestehen auch nach dem Importabbruch;
der Owner endet nach 276,478 Sekunden mit Exit 1 und allen 79 Kindprozessen
beendet. EX2 und Phase 3 fehlen. EX1 hat 7.271 Bytes und SHA-256
`b717e41a8640fa07a85572675b7c68783964f0f1bdf177b981e1058fd13f5115`.

Die bisherigen Fehleraufnahmen entstehen nach der Originalwiederherstellung.
Die nächste Diagnose sichert deshalb den Importzustand unmittelbar vor dieser
Bereinigung: angeforderte Datei/Hash, Status, Quellen und Datensatzmengen,
DocumentsUI-Zustand sowie aktive native Anfrage und ihre Generation-/Session-/
Revisionsbindung. Die Messung ändert weder Produktpfade noch Erfolgskriterien
oder Zeitgrenzen und ersetzt den ursprünglichen Fehler bei einem Diagnosefehler
nicht. Eine Entscheidung zwischen Dateiauswahl, ausdrücklichem Abbruch und
Importverarbeitung wird erst aus diesem noch ausstehenden nativen Zustand
abgeleitet. Run 48971561167 ist ausdrücklich keine erfolgreiche Gesamtabnahme.

Dies ist eine gezielte Prüfung mit einem synthetischen Android-Dateianbieter.
Eine erfolgreiche Debug-Emulatorprüfung gibt keine signierte Produktions-APK frei
und ersetzt keine Abnahme weiterer physischer Geräte oder externer Dateianbieter.

## Zusammenführung und bisherige Desktopbelege

Die vorgeschalteten Prüfungen wurden an belegten veralteten Erwartungen
korrigiert. Die Suite-Tabelle enthielt nicht alle vorhandenen Stufen; die
APK-Liste kannte die bereits mit `880b0fd2334f8a93d774d87f4921dc8c01b748a4`
für #973 eingeführte Netzwerkstatusberechtigung nicht. Die Liste bleibt exakt
und ist zusätzlich an das aktuelle Produktmanifest gebunden. Der
Berechtigungsvertrag besteht einschließlich 42 negativer Fälle; die
tatsächlichen App-Berechtigungen wurden dafür nicht geändert.

In der älteren `calendar-files`-Stufe verglich der Test nach einem ungültigen
Import den Vault unmittelbar mit der Renderer-Baseline, obwohl der vorhandene
Vertrag leere Epoch-Platzhalter unterschiedlich darstellt. Die Korrektur erfasst
beide Ausgangszustände, prüft vorher ihre Konsistenz und verlangt anschließend
vollständige unveränderte Live-/Live- und Vault-/Vault-Vergleiche. Beide
Exportbeobachter sind bereits vor dem Aufruf aktiv; ein schneller Abschluss
kann dadurch nicht zwischen Aufruf und Beobachterregistrierung verloren gehen.

Die Integrationsvorbereitung gegen
`57bf94967de46654d81a2a60cbb156d38462bae0` enthält zunächst alle 24 Produkt-/
Testpfade exakt aus dem Kandidaten 9e4ea887. Darauf wird die hier beschriebene
Importdiagnose ergänzt; sämtliche anderen Main-Einträge bleiben erhalten.
Die zwischenzeitlichen Änderungen an Mac-Archiven (#785), WebDAV
(#973), Regionalantworten (#258) und Dateibuchübergaben (#1052/#1056) bleiben erhalten. Nur die beiden Ergänzungen
am Anfang von `ARBEITSSTAND.md` benötigen eine gemeinsame Dokumentfassung.
Vor der endgültigen Übernahme werden die 24 Produkt- und Testdateien gegen
den tatsächlichen Quellstand des abschließenden nativen Laufs abgeglichen.
Jeder Prüfbeleg behält seinen tatsächlich geprüften Kandidaten; eine spätere
Quellübernahme ist kein weiterer installierter Paketnachweis.

Der vollständige Android-Quellumfang ist trotz unveränderter Produktpfade nicht
mehr identisch: Main ändert die ebenfalls gebundene Mac-`project_ui.py` und
ergänzt zwei Verträge im Projektionsbereich. Der Unterschied betrifft die
Mac-Projektorfunktion; die bereits vorhandenen Android-Projektionsinputs sind
bytegleich. Dennoch wird keine identische Gesamtbindung behauptet. Der nächste
Diagnosekandidat übernimmt das aktuelle Main bereits vor seinem regulären Lauf,
damit der neue gemeinsame Quellenumfang tatsächlich geprüft wird.

Die bereits im Issue verknüpften Desktopbelege bleiben gültig: Der kumulative
Produktpatch und die Vorzustände seiner 13 Dateien sind gegenüber den früheren
Prüfbasen unverändert. [Desktoplauf 48884713035](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48884713035)
belegt sieben Windows-Testgruppen und auf Mac ARM/Intel jeweils UTC und
Europe/Berlin mit 13 bestandenen Fällen sowie einem gezielten Oracle-Skip je
Lauf. Das sind 52 bestandene Ausführungen derselben 13 Fälle. Die 225 Linux-
Prüfungen sind im [vorherigen Prüfabschluss](https://github.com/maik3531/Magnolie-Organizer/issues/947#issuecomment-7637764371)
belegt. Diese Desktopläufe wurden für die neue Android-Instrumentierung nicht
erneut ausgeführt.

Der zwischenzeitlich geänderte Mac-Importhelper aus #785 verwendet auch den
Linux-Parser. Dafür wurden zwei vorhandene Helper-Testmethoden und eine
gezielte #947-Fixtureprüfung im zusammengeführten Baum ausgeführt: drei
erfolgreiche Prüfungen, zwölf tatsächliche `python3 -I -S -B`-Helperprozesse,
keine Fehler oder Auslassungen. Die #947-Datei liefert genau drei getrennte
Termine, keine Jahrestage oder Aufgaben, die verschobene Instanz samt Unicode,
Alarm und unbekanntem Parameter sowie die erhaltene Absage. Die tatsächliche
Vorschau enthält 05.12.2026, 07.12.2027 und 05.12.2029; der abgesagte Slot fehlt.
Alle 37 Projektionsquellen und 13 zusätzlichen Test-/Fixture-/Zeitzoneninputs
dieser Prüfung sind auch nach den jüngsten Main-Änderungen bytegleich. Dies
ist ein Hostnachweis des echten Helpers, kein neuer nativer Mac-Paketnachweis.

Fixture-SHA-256: `bd433aa2f57ce13883d83b789f54d86fc510a65c7a882b2ea774727478e93e5a`.
Parser-Manifest-SHA-256: `5fc8ef7e3451a418c47de3c886f2bbd8056e19b3075d20a723e9e9bcf429ec76`.
