# Native Erinnerungszustellung auf macOS – Prüfpatch zu #680

Dieser Prüflauf beobachtet den vorhandenen Weg vom regulären ICS-Dateiimport
über den gespeicherten Organizerbestand und dessen Erinnerungsprüfung bis zum
echten `UNUserNotificationCenter`. Er gilt für **eine laufende Anwendung im
Vordergrund mit geöffnetem, entsperrtem Buch und erteilter Sitzungseinwilligung**.
Er ist keine Abnahme eines Hintergrunddienstes, des Weckens, eines Neustarts
oder der vollständigen Zeitzonenmatrix von #680.

Die bisherige Mac-Projektion aus #839 belegt den Brückenaufruf. Der vorliegende
Patch schafft die Beobachtung für den noch fehlenden nativen Nachweis; seine
Linux-Hosttests belegen keine macOS-Zustellung.

## Tatsächlicher Prüfstand – 4. Dezember 2026

Geprüfter Quellcommit: `34b899bd85e37f5dd306d5323cbabbe48febc13c`, Tree
`24a2421469c99c0fe13d98a21f19dd9d64f6b4c3`. Der nachfolgende Dokumentationsstand
ergänzt nur diese Nachweise; die instrumentierten Produktquellen bleiben gleich.

| Umgebung | Nachweis |
| --- | --- |
| Linux, Python 3.12.16 / Node 24.22.3 | 44 synthetische Vorbereitungs-/Auswertungsprüfungen; 17 Prüfaussagen im tatsächlichen Parser-/projizierten Import-/Schedulerweg |
| Apple Silicon, macOS 15.8.2, Swift 6.1.2 | Echter Produktbau einschließlich neuer Instrumentierung und Link erfolgreich; 44 synthetische Tests bestanden; Bau 47,88 Sekunden |
| Intel, macOS 15.7.9, Swift 6.1.2 | Echter Produktbau einschließlich neuer Instrumentierung und Link erfolgreich; 44 synthetische Tests bestanden; Bau 59,58 Sekunden |

[Originaler Mac-Lauf, Versuch 1](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47248693976)
und [dauerhafter Nachweis mit Quellhashes](../pruefnachweise/macos-reminder-probe-680/validation.json).
Die 44 Tests sind wiederholte Ausführungen derselben Fälle auf verschiedenen
Systemen. Der CI-Lauf startete die App nicht; Banner, Ton und Zustellung im
installierten Paket bleiben nativ nachzuweisen. Das im Folgenden beschriebene
Prüfverfahren ist dafür vorbereitet.

## Was tatsächlich gemessen wird

| Stufe | Beleg und Grenze |
| --- | --- |
| Dateiauswahl | SHA-256 der Bytes, die `NSOpenPanel` tatsächlich ausgewählt hat; keine automatische Importinjektion |
| Import und Speicherung | Erfolgreiche reguläre Importantwort nach Save ACK, tatsächlich gespeicherte drei Prüfeinträge und deren Zeit-/Datenschutzfelder |
| Freigabe | Betätigung des bestehenden Anwendungsmenüs, dessen Ergebnis und aktuelle macOS-Berechtigungseinstellungen |
| Auftrag | Vorhandener `erinnerung_zeigen`-Aufruf und unveränderte native Request-ID |
| Annahme | Abschluss von `add` ohne Fehler; ausdrücklich noch kein sichtbarer Zustellungsnachweis |
| Nativer Eingang | `willPresent` mit derselben Request-ID und macOS-Zustellungszeit |
| Systemdarstellung | Zwei getrennte Bildschirmbelege und ausdrückliche Bestätigung von Banner und Ton durch den Prüfer |
| Kontrolle | Vertraulicher Prüfeintrag bleibt gespeichert; kein zugehöriger Brücken-/Systemauftrag im vollständigen Beobachtungsfenster |
| Abschluss | Finale Einstellungen und beide Notification-Center-Abfragen abgeschlossen; Entfernung ausschließlich der eigenen Request-IDs angefordert |

Die Produktionsoptionen bleiben `[.banner, .sound]`. Ein leerer Rückgabewert
von `getDeliveredNotifications` ist **kein eigenständiger Fehler**, weil diese
API nur noch in der Mitteilungszentrale vorhandene Einträge liefert. Der Patch
fügt `.list` nicht hinzu, um einen Test künstlich zu erleichtern.

## Bestandteile

- `Sources/MacBeta/ReminderDeliveryProbe.swift`: abschaltbarer nativer
  Beobachter; ohne `MAGNOLIE_REMINDER_PROBE_DIR` nicht aktiv.
- `tools/prepare_reminder_delivery.py`: frisches Laufverzeichnis,
  synthetische ICS-Datei und Bindung an die konkrete App und ihre vorhandenen
  Quellbegleiter.
- `tools/check_reminder_delivery.py`: Auswertung mit getrennten Ergebnissen
  für native Rückrufe, Bild-/Tonbelege und den vertraulichen Kontrollfall.
- `tests/test_prepare_reminder_delivery.py` und
  `tests/test_reminder_delivery.py`: synthetische Prüfungen der Vorbereitung
  und der Fehlklassifizierung; kein nativer Abnahmebeleg.
- `tests/reminder_delivery_fixture.mjs`: tatsächlicher projizierter
  ICS-Import und Scheduler mit synthetischer nativer Hostantwort.

## Native Durchführung

### 1. Den gebauten Kandidaten eindeutig zuordnen

Den Patch zunächst prüfen und in den zu bauenden Quellstand übernehmen. Den
vorhandenen Bauablauf aus `CLOUD-MAC-TESTING.md`/`tools/build_dev.py` verwenden.
Ein altes Bundle ohne diese Instrumentierung ist ungeeignet; der Vorbereiter
weist es ab. Er benötigt die vorhandene `sources.json` aus demselben Bau und
deren vollständigen Commit. Die drei instrumentierten Swift-Quellen müssen
in Quellinventar und gebündeltem Baubericht denselben SHA-256 besitzen; weitere
überlappende Eingaben werden ebenfalls verglichen.

Für eine Paketabnahme die App regulär aus dem bezeichneten DMG übernehmen und
zusätzlich dessen SHA-256 und den bestehenden DMG-Abnahmenachweis in #810
zuordnen. Der Prüfpatch allein weist keine DMG-Montage, Installation,
Notarisierung oder Releasefreigabe nach. Build-/Quellbegleiter sind
Provenienzangaben des Bauablaufs, kein unabhängiger kryptografischer Beweis
einer Kompilat-Quell-Beziehung.

### 2. Einen frischen Lauf vorbereiten

In einer eigenen macOS-Prüfbenutzersitzung arbeiten. Keine zweite Instanz
derselben Bundle-ID gleichzeitig starten. Ein isoliertes Organizerprofil
ersetzt keine getrennte macOS-Benachrichtigungsberechtigung: Diese gehört
weiterhin zur Bundle-ID und zum angemeldeten Systembenutzer.

```bash
python3 Magnolie-Organizer-macOS-Beta/tools/prepare_reminder_delivery.py \
  --app '/absoluter/Pfad/Magnolie Organizer macOS Beta.app' \
  --source-proof '/absoluter/Pfad/sources.json' \
  --source-commit 'VOLLSTAENDIGER_GEBAUTER_COMMIT' \
  --output '/absoluter/Pfad/neuer-prueflauf' \
  --delay-seconds 600
```

`--delay-seconds` erlaubt 120–600 Sekunden, standardmäßig 240. Der erste
Alarm fällt auf die nächste volle UTC-Minute nach dieser Vorbereitungszeit.
Der Serientermin folgt 60 Sekunden später; die Beobachtung endet weitere
90 Sekunden danach. Die Systemuhr wird nicht verändert. Falls die Zeit für
Einrichtung oder Import nicht reicht, einen neuen Lauf erzeugen; keine
abgelaufenen Manifestwerte von Hand verlängern.

Der Befehl überprüft die vorhandene App-Signatur und erzeugt lediglich
Dateien. Er startet keine App, wählt keine Importdatei aus, erteilt keine
Berechtigung und versendet keine Nachricht. Er gibt den konkreten
Startbefehl und die beiden UTC-Zeitpunkte aus.

### 3. Regulären Import und Einwilligung bedienen

Den ausgegebenen Startbefehl ausführen. Die Umgebungsvariable wird nur diesem
App-Prozess übergeben. Er verwendet `neuer-prueflauf/profile` als frisch
angelegtes eigenes Profil. Ein ungültiges oder bereits verwendetes
Laufverzeichnis bricht den Start ab; es gibt keinen Rückfall auf das normale
Benutzerbuch.

Im Organizer:

1. Das neue Buch einrichten und entsperrt lassen. Anzeigezeitzone **UTC**,
   Erinnerungen **an**, Vorlauf **0 Minuten**, Systembenachrichtigung mit
   Bild und Ton wählen. Vertrauliche Erinnerungen ausgeschaltet lassen.
2. Über den vorhandenen ICS-Import und den echten Dateiauswahldialog die
   erzeugte `reminders.ics` auswählen. Die reguläre Übernahme einschließlich
   Speichern abschließen. Zwei Aufgaben und einen Serienmaster kontrollieren.
3. Im Anwendungsmenü **Enable in-app notifications...** wählen und die
   macOS-Freigabe regulär beantworten. Den abschließenden Hinweis schließen.
   Banner und Ton müssen in den Systemeinstellungen erlaubt sein.
4. Spätestens 15 Sekunden vor dem ersten Alarm zum Organizer zurückkehren.
   Während des Beobachtungsfensters im Vordergrund bleiben und die
   Prüfeinträge/Einstellungen nicht bearbeiten. Fokus-/Nicht-stören- oder
   andere Darstellungsunterdrückung muss im Prüfbericht berücksichtigt werden.

Die Datei enthält:

| Fall | Eingabe | Erwartung |
| --- | --- | --- |
| `utc-task` | Öffentliche VTODO mit UTC-Fälligkeit, regulärer Erinnerung und zwei gleichen absoluten VALARMs | Genau eine Meldung |
| `recurring-event` | Öffentlicher VEVENT, `RRULE:FREQ=DAILY;COUNT=2`, regulärer und gleiche absolute Alarme | Genau eine unabhängige Meldung am zweiten Prüfzeitpunkt |
| `confidential-control` | VTODO mit `CLASS:CONFIDENTIAL` und absolutem Alarm am ersten Prüfzeitpunkt; gewöhnliche Aufgabenerinnerung aus | Keine Meldung |

Alle Titel und UIDs enthalten eine neue zufällige Laufkennung. Die Prüfung
ändert weder Kalenderlogik noch Pollingintervall und ruft keine
Benachrichtigungsfunktion als Testersatz direkt auf.

### 4. Sichtbare und hörbare Ausgabe festhalten

Für beide positiven Meldungen einen **eigenen, tatsächlichen PNG-Bildschirmbeleg**
im Laufverzeichnis sichern und Banner, Alarmzeit, Titel sowie Ton prüfen. Der
Organizer muss dabei im Vordergrund bleiben. Der Prüfer ordnet die sichtbare
Lauf-/Fallkennung der entsprechenden `will-present`-Request-ID in
`events.jsonl` zu. Die Request-ID selbst muss nicht im Banner stehen.

Die Datei `observation.json` im Laufverzeichnis erst nach der Beobachtung
ausfüllen. Beispielstruktur mit absichtlich nicht bestandenen Platzhaltern:

```json
{
  "schema": 1,
  "runID": "LAUFKENNUNG_AUS_MANIFEST",
  "executableSHA256": "HASH_AUS_MANIFEST",
  "observer": "KENNUNG_DES_TATSAECHLICHEN_PRUEFERS",
  "confidentialBannerObserved": null,
  "observations": [
    {
      "caseID": "utc-task",
      "requestID": "REQUEST_ID_AUS_DEM_ZUGEHOERIGEN_WILL_PRESENT",
      "bannerVisible": null,
      "soundAudible": null,
      "observedAt": null,
      "screenshot": {"file": "utc-task.png", "sha256": "SHA256_DIESER_PNG"}
    },
    {
      "caseID": "recurring-event",
      "requestID": "REQUEST_ID_AUS_DEM_ZUGEHOERIGEN_WILL_PRESENT",
      "bannerVisible": null,
      "soundAudible": null,
      "observedAt": null,
      "screenshot": {"file": "recurring-event.png", "sha256": "SHA256_DIESER_PNG"}
    }
  ]
}
```

Die `null`-Werte durch **tatsächlich beobachtete** boolesche Werte bzw.
Unix-Zeitpunkte in Sekunden ersetzen. Fehlenden Ton nicht als gehört
bestätigen. Der Auswerter bindet die Dateien über Hashes und kontrolliert
PNG-Format, Laufkennung, Request-ID und Zeitfenster. Er interpretiert die
Pixel oder Audiodaten nicht selbst. Deshalb heißt der Beleg im Ergebnis
ausdrücklich `operator-attested-with-bound-files` bzw. `operator-attested`.

### 5. Auswerten und regulär beenden

Bis `finished` in `events.jsonl` warten. Das Ereignis entsteht erst nach
den abschließenden Settings-/Center-Abfragen; es behauptet nicht, sämtliche
je gestarteten asynchronen Systemaufrufe zu zählen. Anschließend:

```bash
python3 Magnolie-Organizer-macOS-Beta/tools/check_reminder_delivery.py \
  '/absoluter/Pfad/neuer-prueflauf' > '/absoluter/Pfad/neuer-prueflauf/result.json'
```

| Ergebnis | Exitcode | Bedeutung |
| --- | --- | --- |
| `SCOPED_PASS` | 0 | Vollständiger begrenzter Vordergrundnachweis einschließlich bestätigter Bild-/Tonausgabe |
| `NOT_PROVEN` | 2 | Zum Beispiel fehlende Bildbelege, keine ausreichende Freigabe, fehlender nativer Rückruf, vorzeitiges Ende oder Lücken im Beobachtungsfenster |
| `FAIL` | 1 | Widersprüchliche/beschädigte Belege, fremde Kennung, Duplikat, vertrauliche Meldung oder protokollierter Fehler |

`FAIL` bezeichnet auch eine ungültige Prüfkonfiguration; daraus folgt ohne
Analyse kein Produktfehler. `nativeOSReceipt: true` kann zusammen mit
`NOT_PROVEN` erscheinen: Beide nativen Rückrufe sind vorhanden, aber die
Bild-/Ton- oder übrigen Abnahmebelege fehlen. `releaseAcceptance` bleibt
in allen Fällen `false`.

Danach den Organizer regulär beenden. Der Beobachter fordert nur die
Entfernung seiner eigenen Request-IDs an. Er verwendet weder
`removeAllPendingNotificationRequests` noch `removeAllDeliveredNotifications`.
Die Cleanup-Zeile belegt den selektiven API-Aufruf, keinen unabhängig
nachgemessenen Abschluss der OS-Bereinigung. Laufdateien für den privaten
Prüfbericht erhalten; echte Profile und fremde Meldungen nicht bereinigen.

## Reproduktion der Hostprüfungen

```bash
python3 -m unittest discover -s Magnolie-Organizer-macOS-Beta/tests \
  -p 'test_*reminder_delivery.py' -v
```

Der Fixturetest verwendet die vorhandenen Projektionswerkzeuge und den
aktuellen ICS-Parser, anschließend `tests/reminder_delivery_fixture.mjs`
mit derselben erzeugten UI wie die anderen Mac-Hosttests. Die
ausführbare Vorbereitung steht in
`tools/check_reminder_delivery_fixture.py`. Ein synthetischer Vollbeleg in den
Tests ist absichtlich als solcher gekennzeichnet und darf nicht als
native Zustellung veröffentlicht werden.

## Grenzen und Übernahme

Die Zustandsbeobachtung erfolgt alle fünf Sekunden; Abstände über 15 Sekunden
blockieren den positiven Nachweis. Das ist eine begrenzte Abtastung, kein
lückenloser Beweis jeder zwischenzeitlichen Betriebssystemänderung. Bei
Speichervorgängen werden sämtliche folgenden synthetischen Zustände bis zum
Prüfende erneut kontrolliert; ein verschwundener oder veränderter Kontrollfall
kann keinen Erfolg erzeugen.

Die Quellen und der Auswerter sind separat prüfbar. Vor einer nativen
Abnahme bleiben der Apple-SDK-Bau und der beschriebene tatsächliche Lauf auf
der jeweiligen Architektur erforderlich. Apple Silicon und Intel getrennt
belegen. Fehlende Tonausgabe einer Cloud-VM bleibt fehlender Tonbeleg.
Der gezielte Workflow `macos-reminder-probe.yml` baut die echte Anwendung
mit Apple-SDK auf beiden Architekturen und prüft die synthetische Auswertung.
Er startet keine App und gibt keine Pakete oder Zustellung frei.
Die bisherigen Linux-/Tablet-Belege, die vollständige 37-Uhren-Matrix,
Restore/Neustart und Paketfreigabe bleiben bei ihren bestehenden Nachweisen.

Referenzen: [Issue #680](https://github.com/maik3531/Magnolie-Organizer/issues/680),
[Apple: add](https://developer.apple.com/documentation/usernotifications/unusernotificationcenter/add(_:withcompletionhandler:)),
[Apple: zugestellte, noch vorhandene Meldungen](https://developer.apple.com/documentation/usernotifications/unusernotificationcenter/getdeliverednotifications(completionhandler:)),
[Apple: Darstellungsoptionen](https://developer.apple.com/documentation/usernotifications/unnotificationpresentationoptions).
