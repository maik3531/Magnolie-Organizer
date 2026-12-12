# Native Thunderbird-Alarmprobe für #75

Diese Diagnose prüft die tatsächlichen Thunderbird-Module in einer gestarteten
Linux-Laufzeit. Sie implementiert keine Alarmübernahme. Der Dispatcher wird
weder nachgebaut noch ersetzt. Eine eigenständige `CalAlarmService`-Instanz
verwendet den originalen `ListenerSet` und einen originalen `CalAlarmMonitor`.

Der Aufruf benötigt Python 3 und eine bereits heruntergeladene, anhand der
offiziellen Prüfsumme verifizierte Thunderbird-Laufzeit. Es erfolgen weder
Download noch Systeminstallation. `run.py` kopiert die Laufzeit in ein neues
Arbeitsverzeichnis, ergänzt dort die AutoConfig und startet ein frisches
synthetisches Profil mit `--headless --no-remote --offline`. Das Ziel darf
noch nicht existieren und muss außerhalb des Repositorys und der ursprünglichen
Laufzeit liegen.

```sh
python3 tools/thunderbird-alarm-probe/run.py \
  --runtime /pfad/zur/entpackten/thunderbird-laufzeit \
  --output /tmp/magnolie-alarm75-neuer-prueflauf
```

Vorgabe ist Thunderbird **158.0.1**. Eine gezielte Prüfung einer anderen Version
kann `--expected-version` angeben; dadurch wird keine Kompatibilität behauptet.
Das Zeitlimit beträgt 45 Sekunden. Ergebnisse stehen im Zielverzeichnis als
`result.json`, Startnachweis als `native-started.json` und Prozessausgabe als
`runtime.log`. Der Rückgabewert ist nur bei bestandenen Szenarien, passender
Version, unveränderten kopierten Modulbytes und Prozessende 0 erfolgreich.

## Prüfumfang

- Rückgabewerte `false` und `true` eines früheren Observers stoppen den
  originalen AlarmMonitor nicht.
- Eine nie erfüllte Promise blockiert dessen synchronen Aufruf nicht.
- Eine absichtliche Exception stoppt folgende Observer nicht. Die erwartete
  Fehlermeldung im Thunderbird-Protokoll ist Teil dieses Szenarios.
- Das Entfernen eines Observers während des Aufrufs ändert den bereits
  erfassten Observer-Snapshot nicht; es wirkt auf den nächsten Aufruf.
- Die vorhandenen Kalender- und Statusbedingungen `suppressAlarms`, `disabled`
  und `CANCELLED` bleiben wirksam.
- Ein echter nativer Notification-Timer meldet `onNotification`, ohne dafür
  `onAlarm` aufzurufen.
- `dismissAlarm` schreibt die Bestätigung an das Kalenderitem; `snoozeAlarm`
  schreibt Bestätigung und Aufschubzeit. Beide Prüfungen verwenden ausschließlich
  unregistrierte synthetische Speicher-Kalender.

Assertions über empfangene Identitäten werden nach dem Observer-Aufruf geprüft,
damit der originale Dispatcher einen Prüfungsfehler nicht als normale
Observer-Exception verschlucken kann.

## Aussagegrenze

Ton und Alarmfenster sind ausschließlich im Wegwerfprofil deaktiviert. Der
Nachweis betrifft den Eingang beim originalen AlarmMonitor, **keine sichtbare
Betriebssystemzustellung**. Beim Notification-Timer wird nur ein eigener
Prüfbeobachter registriert; es wird kein Desktop-Toast ausgelöst. Die Probe
besucht keine bestehenden Profile, verbindet keine Anbieter und registriert
keine synthetischen Kalender beim globalen Kalenderdienst. Sie bestätigt keine
fehlerfreie Übernahme zwischen laufendem Magnolie und Thunderbird und keinen
Drei-Programme-Geburtstagsfall.

Die SHA-256-Werte der geladenen Alarmservice-, AlarmMonitor- und
ListenerSet-Module werden im Ergebnis festgehalten und gegen die unveränderte
Laufzeitkopie geprüft. Thunderbird-Originalquellen und die übergebene Laufzeit
bleiben unverändert.
