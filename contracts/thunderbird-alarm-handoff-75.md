# Thunderbird: Prüfung der Alarmübernahme (#75)

## Ergebnis und Umfang

Geprüft am 9. Dezember 2026 für
[#75](https://github.com/maik3531/Magnolie-Organizer/issues/75), ausgehend von
Magnolie `main` bei `70a604472e15420cc06be216391fb8e9c52ca368`.

Die vorhandene Thunderbird-Alarmbeobachterschnittstelle bietet **keine
selektive, flüchtige und bestätigte Übergabe vor der Standardanzeige**. Ein
zusätzlicher Magnolie-Beobachter kann einen Alarm empfangen; seine Rückgabe
erteilt dem eingebauten Thunderbird-Monitor weder ein Veto noch eine
Übernahmebestätigung. Eine asynchrone Entscheidung wird nicht abgewartet.

Dieser Prüfstand dokumentiert eine fehlende Integrationsfähigkeit. Er behebt
keine doppelte Erinnerung und aktiviert keine Unterdrückungsoption. Der Wunsch
aus #75 bleibt offen. Die interne Zusammenfassung mehrerer Kalenderkopien in
#928 hat einen anderen Umfang und wurde nicht geändert.

## Exakt geprüfte Version

Der Magnolie-Paketbau legt in
[`account_runtime.py`](../magnolie-organizer-windows/werkzeuge/account_runtime.py)
Thunderbird **158.0.1** für die verwaltete Windows-Kontenlaufzeit fest. Die
Bridge-Version ist 1.2.6; ihre deklarierte Mindestversion 140.0 ist kein
Prüfnachweis für alle Versionen ab 140. Das ältere Kontaktprüfwerkzeug mit
140.8.0esr wurde nicht als Nachweis für 158.0.1 verwendet.

Für die native Probe wurde das unveränderte offizielle Linux-Archiv derselben
Thunderbird-Version separat entpackt und gegen die veröffentlichten
[SHA-256-Prüfsummen](https://archive.mozilla.org/pub/thunderbird/releases/158.0.1/SHA256SUMS)
geprüft:

- Archiv: `linux-x86_64/en-US/thunderbird-158.0.1.tar.xz`.
- SHA-256: `1dc49731b31cc1d820b4dcec678ce2b01aa26c226f6e7cca4ba4807289763ce0`.
- Laufzeit meldet `Mozilla Thunderbird 158.0.1`.
- Build-ID: `20261019221403`.
- Mercurial-Quellstand laut `application.ini`:
  `fa5eda18cb048269b5c9d60db4f2f191d01aefb1` (`comm-release`).
- Offizieller Git-Release-Tag `THUNDERBIRD_158_0_1_RELEASE`:
  [`f2f78300c67742fa015ec1ee8f1d78569c78d7e9`](https://github.com/thunderbird/thunderbird-desktop/tree/f2f78300c67742fa015ec1ee8f1d78569c78d7e9).

Die aus `omni.ja` gelesenen drei Laufzeitmodule sind bytegleich mit den
zugehörigen Dateien des Git-Release-Tags. Die Git-Blob-IDs wurden aus den
entpackten Bytes berechnet:

| Originalmodul in der Laufzeit | Git-Blob-ID |
| --- | --- |
| `modules/CalAlarmService.sys.mjs` | `48b52db184a844e4761c8ace56de6e11a22aa5be` |
| `modules/CalAlarmMonitor.sys.mjs` | `ab37c6207deeeedd13c055e355dcb0a942818a04` |
| `modules/calendar/utils/calDataUtils.sys.mjs` | `0c9f0cd9226916b1d69f732daaeefc6a3337afdb` |

Das ist ein Nachweis der gemeinsamen JavaScript-Alarmimplementierung in der
Linux-Laufzeit. Eine Installation des Magnolie-Windows-Pakets, native
Windows-Benachrichtigungen oder private Benutzerprofile sind damit nicht
abgenommen.

## Belegte Thunderbird-Verträge

### Alarmbeobachter und Standardmonitor

Die [IDL-Schnittstelle](https://github.com/thunderbird/thunderbird-desktop/blob/f2f78300c67742fa015ec1ee8f1d78569c78d7e9/calendar/base/public/calIAlarmService.idl)
definiert `void onAlarm(item, alarm)`. Sie enthält keinen abbrechbaren
Vorabaufruf und keine Zusage, auf ein Promise oder eine externe Quittung zu
warten.

[`ListenerSet.notify`](https://github.com/thunderbird/thunderbird-desktop/blob/f2f78300c67742fa015ec1ee8f1d78569c78d7e9/calendar/base/modules/utils/calDataUtils.sys.mjs)
kopiert die Empfängerliste und ruft anschließend jeden Empfänger synchron auf.
Rückgaben werden ignoriert. Exceptions werden protokolliert, danach wird der
nächste Empfänger aufgerufen. Das Abmelden eines Empfängers während eines
Callbacks entfernt ihn nicht aus dem bereits angelegten Snapshot.

[`CalAlarmService.alarmFired`](https://github.com/thunderbird/thunderbird-desktop/blob/f2f78300c67742fa015ec1ee8f1d78569c78d7e9/calendar/base/src/CalAlarmService.sys.mjs)
prüft vor dieser Verteilung lediglich `suppressAlarms`, `disabled` und den
Terminstatus `CANCELLED`. Die ersten beiden Entscheidungen gelten für einen
Kalender, nicht für einen von Magnolie bestätigten einzelnen Alarm.

Der
[`CalAlarmMonitor`](https://github.com/thunderbird/thunderbird-desktop/blob/f2f78300c67742fa015ec1ee8f1d78569c78d7e9/calendar/base/src/CalAlarmMonitor.sys.mjs)
registriert sich selbst beim Alarmdienst. Sein `onAlarm` nimmt DISPLAY-Alarme
in die eigene Liste auf und steuert anhand der Einstellungen Ton und Dialog.
Er fragt keinen anderen Beobachter nach übernommener Zuständigkeit.

Zusätzlich gibt es einen unabhängigen `onNotification(item)`-Pfad für
kalenderweite Benachrichtigungszeiten. Er verwendet eigene Timer und den
System-Benachrichtigungsdienst. Eine Lösung allein für `onAlarm` würde diesen
zweiten Pfad nicht erfassen.

### Erledigen, Schlummern und Entfernen

`dismissAlarm` setzt bei beschreibbaren Einträgen `alarmLastAck` am Parent,
entfernt gegebenenfalls Snooze-Daten und ruft `calendar.modifyItem` auf.
`snoozeAlarm` setzt ebenfalls einen Parent-ACK und `X-MOZ-SNOOZE-TIME`, bei
Wiederholungen mit Instanzbezug, und schreibt den Kalender. Diese Methoden
sind Änderungen am Erinnerungszustand, keine flüchtige Zuständigkeitsübergabe.

Wird die Änderung nicht übernommen, kann Thunderbird den Zustand im lokalen
Kalendermerkmal `alarms.ignored` ablegen. Ein fehlgeschlagener Snooze-Vorgang
legt im geprüften Stand einen Parent-Eintrag ohne ACK-Zeitpunkt an. Dieser
unterdrückt weitere Alarme des Eintrags. Eine bedingte einmalige
Startup-Migration kann Einträge ohne ACK bereinigen: nur bei noch nicht
gesetztem `calendar.alarms.ignored.legacyCleared` und ausgeschaltetem
`calendar.alarms.showmissed`. Eine Rücknahme bei Magnolie-Ausfall oder bei
jedem Neustart wird nicht zugesichert. Deshalb wird weder eine universell
unbegrenzte Unterdrückung noch eine automatische Rückgabe nach Neustart
behauptet. Der persistente, zu breite Eingriff ist kein Handoff-Vertrag.

`removeAlarmsForItem` entfernt zugehörige Alarm- und Benachrichtigungstimer.
Auch diese Methode bietet keine automatische Wiederherstellung eines einzelnen
übernommenen Alarms nach einem Magnolie-Ausfall.

## Grenzen der bestehenden Magnolie-Integration

### Der Transport ist Anfrage/Antwort

[`ThunderbirdBridge.RunHostAsync`](../magnolie-organizer-windows/ThunderbirdBridge.cs)
erwartet eine Organizer-Anfrage und eine dazugehörige Thunderbird-Antwort.
Eine Thunderbird-Nachricht vor einer Organizer-Verbindung wird ausdrücklich
als unerbetene Antwort abgewiesen; der Host endet mit Status 1.

Die
[`Hintergrundseite`](../magnolie-organizer-windows/app/thunderbird/background.js)
verarbeitet eingehende Anfragen der Reihe nach. Ein eigener Nachrichtenweg
für Alarmangebot, Frist, Annahme, sichtbare Übergabe und Widerruf fehlt.
Kalenderabgleich und ein funktionierendes Native-Messaging-RPC belegen diesen
zusätzlichen Vertrag nicht.

### Importkennung und Live-Quelle sind nicht gleich

| Eingang | Bestehende Quellenkennung |
| --- | --- |
| Lokaler Windows-Import | `thunderbird:<Hash-des-Datenbankdateipfads>:<cal_id>` |
| Lokaler Linux-Import | `thunderbird:<Hash-des-Kalenderdatenverzeichnisses>:<cal_id>` |
| Persönliche Windows-Live-Brücke | `thunderbird-calendar:<persistente-Profil-UUID>:<calendar.id>` |
| Verwaltete Windows-Live-Brücke | `thunderbird-calendar:managed:<persistente-Profil-UUID>:<calendar.id>` |

Der
[`Windows-Importer`](../magnolie-organizer-windows/ThunderbirdCalendarImporter.cs)
erhält UID, `RECURRENCE-ID` und die VALARM-Daten. Sein `ProfileId` ist jedoch
ein Hash des Datenbankdateipfads. Der Linux-Import verwendet den
Kalenderdatenverzeichnispfad. Die
[`Live-Brücke`](../magnolie-organizer-windows/app/thunderbird/api.js)
verwendet dagegen eine persistente UUID im Thunderbird-Profil.

Für einen übernommenen Live-Alarm fehlt daher die belegte Bindung zwischen
Importquelle und laufendem Profil, Kalender, Ereignisrevision,
Wiederholungsinstanz, Alarmdefinition und effektiver Auslösezeit. Derselbe Titel
oder allein dieselbe UID genügt nicht. Absichtlich verschiedene Vorlaufzeiten
müssen getrennt bleiben.

### Verwaltetes Profil und persönliches Thunderbird unterscheiden

Beim Einrichten neuer Google-Kalender setzt Magnolie in seiner eigenen
verwalteten Kontenlaufzeit `suppressAlarms = true`. Das ist eine kalenderweite
Einstellung in Magnolies Hintergrundprofil. Die entsprechenden
Einrichtungsoperationen sind an `managed()` gebunden.

Dieser bestehende Mechanismus ist keine selektive Übernahme aus einem
persönlichen Thunderbird-Profil. Der Windows-Importer öffnet die persönlichen
Kalenderdatenbanken `ReadOnly`; Linux liest temporäre Datenbankkopien.
Die Probe ändert diese Pfade nicht.

### Annahme einer Meldung ist keine passende Übernahmequittung

Der Windows-Scheduler persistiert seine lokale Fälligkeitsmarkierung vor dem
Aufruf der Anzeige. Unter Linux beschreibt `NativeNotifications.show()` sein
Ergebnis ausdrücklich als Annahme durch den Dienst und nicht als Garantie der
Sichtbarkeit. Keiner dieser bestehenden Pfade bestätigt Thunderbird die
vollständige Übernahme eines exakt gebundenen Alarms.

## Wiederholbare Prüfung

Die zugehörige native Prüfquelle liegt unter
[`tools/thunderbird-alarm-probe`](../tools/thunderbird-alarm-probe/).
Sie verwendet ausschließlich eine separate Thunderbird-Laufzeit, ein neues
Prüfprofil und synthetische Kalenderdaten. Die originalen Alarmmodule werden
nicht verändert.

Für die Probe sind Alarmdialog und Ton nur im neuen Prüfprofil deaktiviert.
Geprüft wird die synchrone Aufnahme des Alarms in die Liste des originalen
`CalAlarmMonitor`; sichtbare Thunderbird-Dialoge, Töne oder Systemtoasts sind
damit nicht getestet. Der Timerfall verwendet einen echten nativen Timer und
belegt den separaten `onNotification`-Aufruf, ruft jedoch keinen
System-Anzeigedienst auf. Die Erledigen-/Schlummern-Fälle speichern ausschließlich
in einem nicht registrierten synthetischen Speicher-Kalender.

Die Probe charakterisiert die vorhandene Schnittstelle. Ein erfolgreicher
Prüflauf bedeutet, dass die fehlende Cancellation reproduziert wurde; er
bedeutet nicht, dass die Alarmübernahme implementiert ist.

### Tatsächliche Ergebnisse

Die native Probe unter Thunderbird 158.0.1 bestand **9 von 9 Szenarien**;
der Prozess endete mit Status 0. Die Versionsprüfung und die oben genannten
Modulidentitäten stimmen mit der geprüften Laufzeit überein.
Der unveränderte strukturierte
[Ergebnisbericht](thunderbird-alarm-handoff-75-result.json) ist beigefügt;
seine SHA-256 lautet
`13feb0750ca2411a02271a4f78d04452023343e897a6dbe1a6ecbf9e177411c8`.

| Szenario | Beobachtetes Ergebnis |
| --- | --- |
| Beobachter gibt `false` zurück | Originalmonitor nimmt den Alarm synchron auf. |
| Beobachter gibt `true` zurück | Originalmonitor nimmt den Alarm synchron auf. |
| Beobachter gibt ein unerfülltes Promise zurück | Originalmonitor wartet nicht darauf. |
| Beobachter wirft einen Fehler | Originalmonitor wird trotzdem aufgerufen. |
| Beobachter meldet den Monitor während des Callbacks ab | Aktueller Snapshot erreicht ihn noch; der nächste Aufruf nicht mehr. |
| Kalender stumm/deaktiviert oder Termin abgesagt | Vorhandene Quellprüfungen verhindern den Aufruf; der normale Alarm erreicht den Monitor. |
| Eigener nativer Benachrichtigungstimer | Ein `onNotification`-Aufruf, kein `onAlarm`-Aufruf. |
| `dismissAlarm` im Speicher-Kalender | ACK wird am Kalenderitem gespeichert, die Alarmdefinition bleibt erhalten. |
| `snoozeAlarm` im Speicher-Kalender | ACK und Snooze-Zeit werden am Kalenderitem gespeichert. |

Zusätzlich bestand der vorhandene
`magnolie-organizer-windows/tests/thunderbird-environment.js`-Test. Der
separate `thunderbird-bridge.js`-Test konnte in dieser Umgebung wegen des
fehlenden Pakets `jsdom` nicht starten; er wird nicht als bestanden gezählt.
Es wurden keine vollständige Windows-Testsuite, realen Onlinekonten oder
Systembenachrichtigungen geprüft.

## Entscheidung und Wiedereinstieg

Für die vorhandene Kombination wird **keine automatische selektive
Thunderbird-Alarmübernahme angeboten**. Kalenderweites Abschalten,
vorsorgliches Erledigen/Schlummern und das Entfernen des eingebauten Monitors
sind kein Ersatz für die in #75 verlangte Rückfallsicherheit.

Ein erneuter Implementierungsversuch benötigt zunächst einen unterstützten
Vorabvertrag im tatsächlichen Anzeigepfad oder einen ausdrücklich neu zu
entwickelnden Integrationsadapter. Dieser muss die Standardanzeige nur für
den exakt zugeordneten Alarm zurückhalten können und sie bei fehlender
Zuordnung, fehlender Freigabe, Fristablauf oder verlorener Übernahme wieder
zulassen. Dafür werden zusätzlich die native Profil-/Quellenbindung, ein
geeigneter bidirektionaler Transport und ein überprüfbarer Übergabezustand in
Magnolie benötigt.

Erst danach ist die positive Drei-Quellen-Geburtstagsprobe sinnvoll. Die
anschließende Abnahme muss gleiche Titel mit anderer UID, andere Alarmzeiten,
abweichende Wiederholungsinstanzen, fremde Profile, Neustart, Sperre,
Berechtigungsentzug und einen Ausfall zwischen Übergabe und Anzeige enthalten.
Allgemeine fremde Mailbenachrichtigungen müssen erhalten bleiben. Diese
Produktabnahme ist mit dem vorliegenden Vertragsnachweis nicht bestanden.
