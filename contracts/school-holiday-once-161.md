# Schulferien: optionaler Einmalalarm pro belegtem Zeitraum (#161)

## Arbeitsbasis und Bedienung

Basis ist `63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e` nach dem übernommenen
Quellenpatch #961. Dieser Stand ergänzt die Produktimplementierung; er ist
keine Veröffentlichung installierbarer Pakete.

Unter **Einstellungen → Erinnerungen** lässt sich **Einmal pro
Schulferienzeitraum erinnern** einschalten. Die Einstellung ist für neue und
bestehende Bücher zunächst aus. Die Meldung wird am ersten Ferientag um
08:00 Uhr in der gewählten Organizer-Zeitzone fällig, abzüglich des allgemeinen
Vorlaufs von höchstens 120 Minuten. Die vorhandene Einstellung für verpasste
Erinnerungen und das 72-Stunden-Nachholfenster bleiben maßgeblich.

Importierte Kalender müssen weiterhin ausdrücklich als reine
Schulferienquelle ausgewählt sein. Ihre gewöhnlichen Standard-, individuellen,
relativen und absoluten Alarme bleiben unterdrückt. Kalenderdarstellung und
ursprüngliche Alarme bleiben gespeichert. Der neue Einmalalarm ist eine
separate Projektion, keine Reaktivierung der ursprünglichen ICS-Alarme.

Ein mehrtägiger Ganztagstermin mit stabiler externer UID beschreibt eine
belegte Periode. Einzelne Tageszeilen werden nicht über Namen oder angrenzende
Daten zusammengelegt. Ihre bewusste Zuordnung zu einem gemeinsamen Zeitraum
wird als `schulferienPeriode: {id, von, bis}` gespeichert. Ohne solche
Zuordnung bleiben Tageszeilen in ausgewählten Ferienquellen stumm.

## Periodenidentität

Die gemeinsame Identität beginnt mit `school-holiday-once:` und enthält
anschließend den SHA-256-Hash einer längenpräfixierten UTF-8-Folge. Jeder
Bestandteil wird mit seiner UTF-8-Byteanzahl, einem Doppelpunkt und dem
unveränderten Text serialisiert. Keine Trim-, Großschreibungs- oder
Unicode-Normalisierung verändert Quellenkennungen.

| Datenart | Identitätsbestandteile vor dem Hash |
| --- | --- |
| Native Anbieterperiode | `v1, native, Anbieter, Land, sourceScope, Datensatz-ID` |
| Importierter mehrtägiger Einzeltermin | `v1, import, Quellenfeld, Quellen-ID, uid, UID, leer` |
| Bewusste Gruppe importierter Tageszeilen | `v1, import, Quellenfeld, Quellen-ID, period, Gruppen-ID, leer` |
| Serienvorkommen | `v1, occurrence, Basis-Schlüssel des UID-Termins, ursprüngliches Vorkommensdatum` |

Die Anbieter-ID von OpenHolidays wird als additives `ferienPeriodenId` durch
Parser, Gruppierung, Oberfläche, Speicherung und native Ports erhalten. Sie
wird nur aus tatsächlich gültigen, unveränderten Ganztags-Schulferienwerten
übernommen. Die bestehenden offiziellen Quellen verwenden ihre vollständige
Herkunft aus `sourceId`, `sourceRecordId`, `sourceScope` und geprüftem
`sourceRevision`. Eine unvollständige stärkere Herkunft erlaubt keinen
Fallback auf eine andere Anbieteridentität.

Titel, übersetzte Namen, lokale Objekt-IDs, Quellenrevision, Vorlauf sowie
Start- und Enddatum eines Einzelzeitraums gehören nicht zum Schlüssel.
Wiederimport und Datumskorrektur behalten daher denselben Beleg. Derselbe
UID-Text in einer anderen Quelle oder einem anderen Quellenfeld bleibt
getrennt. Widersprüchliche Zeiträume derselben Identität werden unterdrückt.
Ungültige, für die Anzeige reparierte Herkunfts-/Datumsfelder werden durch
gespeicherte Invaliditätsmarker daran gehindert, einen Einmalalarm freizugeben.

Native Perioden gelten nur für das aktuell ausgewählte Land und die
ausgewählte Region beziehungsweise eine bewusste Auswahl aller Regionen.
Regionale Elternbeziehungen stammen aus dem vorhandenen geprüften Katalog;
Zeichenkettenpräfixe und öffentliche Feiertagsaliase begründen keine
Schulferienzuständigkeit. Ein Wechsel der Auswahlregion verändert nicht die
Identität desselben Anbieter-Datensatzes.

### Serien und Datumsänderungen

Jedes ursprüngliche Ganztagsvorkommen einer Serie erhält einen eigenen
Schlüssel. Eine abgetrennte Verschiebung oder `RANGE=THISANDFUTURE` behält die
ursprüngliche `RECURRENCE-ID`; auch ohne früheren Zustellbeleg darf am alten
Datum kein zusätzlicher Alarm übrig bleiben. Master und Ausnahmen werden
innerhalb des exakten Quellenfeld-/ID-Paars verbunden.

Vertrauliche oder ausgeschlossene Ausnahmen müssen die ursprüngliche
Masterinstanz trotzdem zurückziehen. Private Folgeausnahmen werden in der
reduzierten Hintergrundkopie als inhaltlose Bereichssperre erhalten. Titel
und weitere private Inhalte gelangen dabei nicht in die Kopie.

Eine Neudefinition des Serienmasters (`DTSTART`/`RRULE`) ohne ursprüngliche
Vorkommensidentität ist fachlich eine andere RFC-Serienmenge. Der Patch erfindet
keine Zuordnung allein aus Jahr, ähnlichem Titel oder zeitlicher Nähe. Für
Anbieter, die einzelne Ferienzeiträume korrigieren, ist eine stabile UID je
Periode oder eine explizite gemeinsame Periodenkennung erforderlich.

## Dauerhafte Zustellung und Fehlerverhalten

Einmal-Belege unterliegen nicht dem üblichen zeitlichen Löschen gewöhnlicher
Erinnerungsbelege. Ausschalten, erneutes Einschalten, Wiederimport und Neustart
entfernen sie nicht. Linux und Windows enthalten die Einmalperioden auch in
den reduzierten Hintergrund-/Kennwortprojektionen. Serien bleiben dabei
schmale, fortlaufend expandierbare Planungsbeschreibungen; es gibt keinen
auf wenige Kalenderjahre beschränkten Alarmsnapshot. Vertraulichkeits- und
Gruppenausschlussregeln bleiben wirksam.

Vor der Übergabe an den Benachrichtigungspfad wird der Einmalbeleg dauerhaft
gespeichert. Linux serialisiert konkurrierende Erinnerungsdurchläufe über
eine Prozesssperre. Windows verwendet den bestehenden Scheduler-/AtomicStore-
Pfad, das Tablet den verschlüsselten Vault. macOS verwendet einen privaten,
buchgebundenen Belegspeicher und prüft die gespeicherte Freigabe vor der
nativen Benachrichtigung.

Ein vorhandener beschädigter Belegspeicher wird nicht durch einen leeren
ersetzt. Einmalalarme bleiben in diesem Fall gesperrt; der Fehler wird
gemeldet. Ein ungewisser Schreibabschluss gibt einen möglicherweise bereits
gespeicherten Beleg nicht blind erneut frei.

Dies ist eine **höchstens einmalige Übergabe pro gespeicherter
Periodenidentität**, keine Garantie einer sichtbar genau einmaligen
Betriebssystemzustellung. Ein Prozessabbruch nach dauerhaftem Beleg und vor
der tatsächlichen Anzeige kann eine Meldung verlieren. Der Beleg bleibt
erhalten, damit derselbe Zeitraum anschließend nicht mehrfach meldet.

macOS behält die vorhandene Produktgrenze: Erinnerungen erfolgen bei
geöffneter und entsperrter Anwendung mit erteilter Benachrichtigungsfreigabe.
Dieser Patch behauptet keinen neuen macOS-Hintergrund- oder Weckdienst.

Das Tablet plant konkrete Zeitpunkte für 370 Tage im Voraus und behält sie
über Neustarts. Eine fortlaufende jährliche Seriennachplanung ohne erneutes
Öffnen beziehungsweise Speichern ist damit nicht verbunden.

## Prüfung und Fortsetzung

Der Stand enthält ausführbare Linux-, Windows-, Desktop-Web-,
macOS-Projektions-, Swift-, Tablet-Projektions- und JVM-Regressionen.

| Ausgeführte Prüfung | Ergebnis |
| --- | --- |
| Linux: Einmalalarm, Quellen, Serien, Kennwortprojektion, regionale Erinnerungen | 245 Tests und acht Untertests bestanden; davon 55 neue Einmalalarmfälle |
| Windows: reguläre CoreTests, Filter `Reminder /` | 7/7 Testgruppen bestanden, darin 235 Einmalalarm-Assertions |
| Windows: Produktquellbau mit SDK 8.0.408 auf Linux | Erfolgreich, keine Warnungen/Fehler |
| Beide echten Desktopskripte: Einmalalarm-UI | 22 Szenarien, 266 Assertions bestanden |
| Bestehende Quellen-UI mit echtem ICS-Import | 22 Szenarien, 468 Assertions und 89 Vertragsvektoren bestanden |
| Mac: tatsächliche Editorprojektion | 104 Checks bestanden |
| Tablet: tatsächliche Speicher-/Alarmprojektion | 89 Quellenfälle, 30 Editor-Matrixfälle und weitere Opt-out-/Vertraulichkeitsprüfungen bestanden |
| Kataloggenerator und 19 Übersetzungen je Desktopedition | Reproduzierbar beziehungsweise mit GNU msgfmt geprüft |

Swift-/JVM-Nativtests werden auf einem getrennten Reviewzweig ausgeführt.
PowerShell ist auf dem lokalen Prüfhost nicht verfügbar; der erweiterte
Windows-Quellpakettest wurde hier nicht ausgeführt. Quellbauten und
synthetische Zustell-Doubles ersetzen keine Abnahme installierter Pakete
oder sichtbarer Betriebssystemmeldungen.

Gezielte Linux-Reproduktion:

```sh
python3 -m pytest -q magnolie-organizer/pruefungen/test_school_holiday_once.py \
  magnolie-organizer/pruefungen/test_school_holiday_sources.py \
  magnolie-organizer/pruefungen/test_native_recurrence_regressions.py \
  magnolie-organizer/pruefungen/test_reminder_projection.py \
  magnolie-organizer/pruefungen/test_regional_reminders.py
```

Desktop-Webprüfung:

```sh
node magnolie-organizer/pruefungen/school-holiday-once-ui.cjs
```

Windows im Quellenverzeichnis:

```sh
dotnet run --project tests/CoreTests.csproj -c Release -- 'School holiday once'
dotnet run --project tests/CoreTests.csproj -c Release -- 'Reminder /'
dotnet build MagnolieOrganizer.Windows.csproj -c Release
```

Die genaue Filterbezeichnung wird vom Testprogramm ausgegeben. Ein eigener
Reviewzweig bindet native Swift-/Android-Quellprüfungen an den dort tatsächlich
ausgeführten Commit; seine Prüfworkflow-Datei gehört nicht zur Produktänderung.
