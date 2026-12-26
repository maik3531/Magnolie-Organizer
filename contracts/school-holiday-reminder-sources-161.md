# Schulferien: quellengebundene Alarmunterdrückung (#161)

## Befund und Korrektur

Arbeitsbasis: `e002438e3594f0102c76f7ca9370ab6602b55584` (`main`).
Die normale ICS-Übernahme speichert Schulferien als Termine. Ohne eine eigene
Quellenentscheidung erhalten diese dieselben Standard-, individuellen und
ICS-Erinnerungen wie andere Termine. `standardErinnerung=false` allein ist
kein Abschalter für alle diese Wege.

Der Gegenlauf mit dem unveränderten Linux-Programmkern, der vorhandenen echten
OpenHolidays-ICS und einem gleichnamigen privaten Vergleichstermin lieferte
zwei Alarme. Auf der korrigierten Quelle mit ausdrücklich ausgewähltem
Ferienkalender blieb genau der private Alarm erhalten. Die ursprüngliche
Fixture liegt unter
`magnolie-organizer/pruefungen/fixtures/openholidays-schulferien-bw-2026.ics`;
sie ist ein historischer Strukturbeleg, keine neue Freigabe ihrer Ferientermine.

## Bedienung

Beim Dateiimport gibt es zusätzlich **„Kalenderdatei mit Schulferien
(.ics/.vcs/.lcs) …“**. Diese bewusste Auswahl bindet die tatsächlich importierten
Quellen vor dem ersten Speichern an die stumme Ferienregel. Der gewöhnliche
Kalenderimport behält sein Verhalten.

Bereits vorhandene reine Ferienkalender können unter **Erinnerungen →
Importierte Schulferienkalender** ausgewählt werden. Die Auswahl wird direkt
gespeichert. Sie gilt für alle Erinnerungen aus dem gewählten Kalender und
kann wieder aufgehoben werden. Die Termine und ihre ursprünglichen Alarme
bleiben gespeichert und im Kalender sichtbar. Gemischte Kalender bleiben
unmarkiert; die Anwendung stuft sie nicht aufgrund einzelner Titel oder
Kategorien ein.

Native Schulferien in `feiertage` bleiben wie bisher standardmäßig stumm.
Die neuen Texte sind in allen 20 Oberflächensprachen vorhanden: englische
Originaltexte und 19 übersetzte PO-Kataloge einschließlich Obersorbisch.

## Identitätsvertrag

Die lokale Auswahl wird im Buch gespeichert:

```json
{
  "einstellungen": {
    "erinnerung": {
      "schulferienQuellen": [
        { "feld": "icsQuelleId", "id": "ics:example" }
      ]
    }
  }
}
```

Ein Termin verwendet genau die erste vorhandene, nichtleere Identität in
dieser Reihenfolge: `icsQuelleId`, `syncKalenderUid`, `kalenderQuelle.id`.
Fehlend, `null` und `""` erlauben die nächste Identität. Ein anderer falscher
Typ, mehr als 2048 UTF-16-Codeeinheiten oder C0-/DEL-Steuerzeichen machen
die Identität ungültig. Eine ungültige vorrangige Identität gibt keinen
nachrangigen Alias für die Stummschaltung frei.

Verglichen wird das genaue Paar aus Feld und ID. Leerraum, Großschreibung
und Unicode-Normalform werden nicht verändert. Anzeigename, Titel,
`CATEGORIES`, `PRODID`, UID-Muster, Ganztag und Datum verleihen einer Quelle
keinen Ferientyp. Falschtypisierte Identitäten werden beim Normalisieren und
Zusammenführen nicht in gültig aussehende Zeichenketten umgewandelt; solche
Einträge werden auch nicht anhand eines nachrangigen Alias zusammengelegt.

Die Normalisierung berücksichtigt höchstens die ersten 256 Rohregeln und
entfernt ungültige und doppelte Regeln. Die Bedienoberfläche und der bewusste
Ferienimport lehnen eine Überschreitung der 256 unterschiedlichen Quellen ab,
bevor neue Kalenderdaten übernommen werden. Eine fehlende Auswahl bedeutet
das bisherige Erinnerungsverhalten.

Die Auswahl bleibt bei erneutem Import derselben Quellenidentität erhalten.
Eine andere Quelle erbt sie nicht, auch wenn Kalendername, UID, Titel oder
Daten übereinstimmen. Ein neues Herkunftssystem mit anderer ID benötigt
seine eigene bewusste Auswahl.

## Import und Scheduler

Der besondere Dateiimport verwendet einen lokal erzeugten, einmaligen
`schulferienToken`, der an das offene Buch gebunden ist. Die native
Dateiübernahme beziehungsweise ihr vorhandener Transaktionsadapter gibt nur
diesen Anforderungskontext zurück. Ein importiertes Feld stellt keine lokale
Auswahl her. Unbekannte, verbrauchte und buchfremde Datenantworten werden
verworfen. Wiederholte Abbruchbereinigung bleibt ein wirkungsloser Vorgang.

Die Quellidentitäten werden vor und nach der Normalisierung verglichen.
Importierte Sammlungen und Quellenregeln werden zunächst in einem getrennten
Entwurf zusammengeführt und erst nach vollständigem Erfolg gemeinsam in das
Buch übernommen. Ein Abbruch, ein Buchwechsel oder ein später Mergefehler
hinterlässt keinen halben Ferienimport ohne Quellenregel.

| Ausgabe | Stelle der Entscheidung |
| --- | --- |
| Linux | Vor Serienexpansion, relativen und absoluten Alarmen; außerdem vor Kennwortprojektion und Berechnung des nächsten Weckzeitpunkts |
| Windows | Vor direkter Terminauswertung sowie vor Laufzeit- und Kennwortprojektion |
| macOS | In der tatsächlich erzeugten Kalender-Erinnerungsprojektion vor den absoluten und relativen Alarmen |
| Android-Tablet | Vor der Projektion aller nativen Alarmkandidaten |

Die reduzierte Linux-/Windows-Erinnerungskopie enthält weder die
ausgeschlossenen Termine noch das Quellenregister. Kalenderdaten werden
durch den Filter nicht gelöscht oder umgeschrieben. Einmal bewusst gesetzte
Quellenregeln benötigen bei automatischen Folgeläufen keine erneute Bestätigung.

## Regressionen und Reproduktion

Die gemeinsame Fixture
`contracts/fixtures/holiday-reminder-sources-161.json` enthält 89 unabhängig
festgelegte Identitäts-, Zuordnungs- und Normalisierungsfälle. Die
Integrationstests verwenden außerdem die echten Produkt-ICS-Decoder und die
bestehenden Scheduler beziehungsweise die vollständigen Webprojektionen.

Linux:

```sh
python3 -m pytest -q \
  magnolie-organizer/pruefungen/test_school_holiday_sources.py \
  magnolie-organizer/pruefungen/test_native_recurrence_regressions.py
```

Bestanden: 99 neue Fälle und 60 vorhandene Scheduler-/Serienregressionen,
zusammen 159. Erfasst sind unter anderem die sieben echten ICS-VEVENTs,
gleichnamige private Quellen, Tageszeilen, relative und absolute Alarme,
individuelle Erinnerungen, Kennwortprojektion, nächster Weckzeitpunkt,
Rücknahme der Auswahl, gespeicherte Zustellbelege sowie das native
Token-Echo bei Erfolg, Abbruch und Fehler.

Windows, im Verzeichnis `magnolie-organizer-windows`:

```sh
dotnet run --project tests/CoreTests.csproj -c Release -- 'School holiday sources'
dotnet run --project tests/CoreTests.csproj -c Release -- 'Reminder /'
dotnet build MagnolieOrganizer.Windows.csproj -c Release
```

Mit dem bestehenden SDK 8.0.408 bestanden die neue C#-Integration und alle
sechs ausgewählten Reminder-Testgruppen. Der Windows-Produktquellbau
einschließlich der nativen Importbrücke endete ohne Warnungen und Fehler.
Die C#-Prüfung umfasst echte Dateipersistenz und erneute Scheduler-Instanzen.

Die Desktop-Webregression läuft mit:

```sh
node magnolie-organizer/pruefungen/school-holiday-sources-ui.cjs
```

Bestanden: 22 Szenarien mit 468 Assertions gegen beide tatsächlichen
Desktop-Oberflächen. Dazu gehören die 89 gemeinsamen Vertragsfälle,
normalisierte und gespeicherte Quelldaten, der erste bewusste Import,
Wiederimport, Rücknahme, Neustart, Quellendrift während eines großen Imports,
Abbruch und veraltete Antworten. Ein später Mergefehler lässt das gesamte
ursprüngliche Buch samt Quellenregel unverändert. Identische ID-Zeichenketten
in verschiedenen Quellenfeldern und verschiedene Fallback-Quellen bleiben
auch beim Import getrennt.

Die neue UI-Prüfung bestand ebenfalls in einem gezielt isolierten
Windows-Standalone-Quellenlayout und mit CRLF-Quelldateien. Das Layout enthält
den ursprünglichen ICS-Beleg und dessen an den Datei-Hash gebundenen
Parserexport. Im Repository wird der Export gegen den echten Python-Parser
abgeglichen; lediglich der vom Host abhängige Änderungszeitstempel einer
floating `CREATED`-Angabe ist aus diesem Vergleich ausgenommen. Die
C#-Integration liest auch im isolierten Layout direkt die ursprüngliche ICS.
Die bestehenden Quellpaket-Inventare und Testauswahlen enthalten die neuen
Prüfdateien. Ein vollständiger PowerShell-Quellarchiv-/Release-Gate wurde auf
diesem Host ohne PowerShell nicht ausgeführt.

Die unmittelbar betroffenen bestehenden Desktop-Regressionsprüfungen
bestanden ebenfalls: 56 Kalender-Synchronisationsfälle, 24
Datenabgleichsfälle sowie der tatsächliche Python-Codec mit alten
Android-Serienaliasen, Speichern und Wiederöffnen in beiden Oberflächen.

Die abschließenden Mac-/Tablet-Läufe gegen die erzeugten Oberflächen:

| Prüfung | Ergebnis |
| --- | --- |
| macOS Erinnerungs-/UI-Projektion | 480 Checks, darin die 89 Quellenfälle |
| macOS Dateiimport mit echtem FileHelper | 153 Checks plus 17 VCF-/LDIF-Parserfälle |
| macOS alte Kalenderaliase | 108 Checks |
| macOS Systemkalender | 327 Checks |
| Gemeinsame Serienidentität | 31 Fälle; aktuelle Projektion und exakte Rückprojektion |
| Android-Tablet Webprojektion | 211 Checks, darin die 31 Serienfälle |
| Android-Tablet Alarmmatrix | 29 Fälle plus die 89 Quellenfälle |

Die Mac-Dateiimport- und Aliasprüfer bestätigten zusätzlich, dass die
Produktquellen während ihrer Läufe unverändert blieben. Das gemeinsame
Projektionsmanifest erhält sowohl den aktuellen Quellenschutz als auch die
bisherige historische Adaptervariante. Die 19 PO-Kataloge wurden mit GNU
`msgfmt` kompiliert. Der unabhängige Abschlussreview fand keine offenen
Blocker; er führte die 89 Vertragsfälle nochmals gegen die Produktfunktionen
aus und prüfte den Quellenvergleich und die verlustfreie Rückprojektion.

## Umfang und verbleibende Abnahme

Diese Korrektur liefert die Quellenzuordnung und den stummen Standard für
importierte Ferien. Der im Issue zusätzlich gewünschte optionale **einmalige
Zeitraumalarm** wird damit nicht behauptet. Dafür fehlen bei allgemeinen
Tageszeilen eine belegte gemeinsame Periodenidentität und eine zu
Datumsänderungen, Wiederimport und Neustart passende dauerhafte Zustellregel.
Eine solche Identität wird hier nicht aus ähnlichen Namen oder angrenzenden
Datumswerten erfunden. Dieser Rest bleibt in #161 dokumentiert.

Die genannten Nachweise sind Quell-, Host- und Projektionsprüfungen. Sie
ersetzen keine Installation und tatsächliche Betriebssystemzustellung der
neu gebauten Linux-, Windows-, macOS- und Android-Pakete. Dieser Patch ist
keine Paketveröffentlichung. Insbesondere standen weder ein nativer
Swift-/AppKit-/EventKit-Bau noch eine Windows-GUI- oder Android-Geräteabnahme
zur Verfügung; der Windows-Quellbau lief mit dem .NET-SDK auf dem Linux-Host.
