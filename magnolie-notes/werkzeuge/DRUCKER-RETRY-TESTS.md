# Notes: reguläre Gradle-Regressionen für die Druckersuche (#956)

## Einbindung und Ausführung

`DruckerSucheTest` liegt im regulären `app/src/test` und gehört damit zum
öffentlichen `:app:testReleaseUnitTest`. Der vorhandene
`werkzeuge/release-gate.sh` ruft diesen Task bereits auf. Es werden weder ein
separates Prüfprogramm noch zusätzliche Testabhängigkeiten benötigt.

Aus `magnolie-notes`, mit der festgelegten Werkzeugkette und vollständig
vorbereiteten Gradle-/Robolectric-Abhängigkeiten:

```sh
./gradlew --offline --no-daemon --dependency-verification strict \
  -PmagnolieFdroid=true :app:testReleaseUnitTest --rerun \
  --tests '*.DruckerSucheTest' \
  --tests '*.DruckerEinstellungenTest'
```

Ohne die beiden `--tests`-Filter läuft der gesamte öffentliche Unit-Testtask.
`magnolieCrossTests=true` ist hier nicht zu setzen: Dieser getrennte Modus
beschränkt den Lauf auf die ausdrücklich benannten Cross-Plattform-Klassen.
`--rerun` erzwingt die tatsächliche erneute Testausführung. Der bestehende
Gradle-Wächter weist leere Läufe und übersprungene Tests zurück.

`magnolieFdroid=true` ermöglicht den Hosttest ohne privaten Signierschlüssel.
Der Befehl fordert keinen APK-Bau und keine Installation an.
Abhängigkeitssperren, strikte Verifikation und Releasegate-Prüfsummen bleiben
unverändert. Der JUnit-Bericht entsteht unter
`app/build/test-results/testReleaseUnitTest/`.

## Tatsächlich geprüfte Produktpfade

Die Klasse verwendet die produktive `DruckerSuche`, echte Android-NSD-Typen und
eigene TCP-Endpunkte auf `127.0.0.1`. Ein Robolectric-Shadow erfasst die
Discovery- und Resolve-Listener und liefert gezielt erfolgreiche, fehlerhafte
oder verspätete Rückmeldungen. Eine Ankündigung und eine erfolgreiche
Namensauflösung allein reichen nicht für die Erreichbarkeitsassertion.

Die einzige zusätzliche Produktschnittstelle ist ein optionaler
`CoroutineDispatcher`; sein Standard bleibt `Dispatchers.IO`. Im Test laufen
die Coroutinen auf einem Android-Handler an Robolectrics pausiertem Main-Looper.
Die Uhr steuert damit sowohl `delay` als auch `withTimeoutOrNull`. Die
Produktgrenzen von 5.000 ms für die Auflösung, 15.000 ms für den periodischen
Versuch und 1.000 ms für TCP-Verbindungen werden nicht verkürzt oder ersetzt.
Es gibt keine Echtzeit-Sleeps, keine nachgebaute Retry-Zustandsmaschine und
keine Ersatzklassen im Paket `android.*`.

| Prüfbereich | Erwartung |
| --- | --- |
| IPP und IPPS | Beide Diensttypen werden gesucht; gleichnamige Dienste bleiben getrennt. |
| Transienter Fehler | Ohne erneutes Found-Ereignis folgt bei 15.000 ms die zweite Auflösung; bei 14.999 ms noch nicht. |
| Wiederholte Fehler | Weitere Fehler erzeugen höchstens den nächsten periodischen Versuch. |
| Resolver-Timeout | Bei 4.999 ms bleibt der Resolver belegt; bei 5.000 ms kommt der nächste Dienst an die Reihe. |
| Späte Timeout-Rückmeldung | Der alte Versuch kann weder den neuen erfüllen noch dessen Erfolg zurücknehmen. |
| Fehlende/ungültige Endpunkte | Fehlender Host sowie Ports 0, -1 und 65.536 bleiben erfolglos und erneut auflösbar. |
| Synchrone NSD-Ausnahme | Eine RuntimeException beendet die Wiederholbarkeit nicht. |
| Duplikate | Vor, während und nach erfolgreicher Auflösung entsteht keine zusätzliche Resolver-Arbeit. Ein abschließender Punkt im Diensttyp ändert die Identität nicht. |
| Serieller Resolver | Drei Dienste werden nacheinander aufgelöst. |
| 64-Dienste-Grenze | Fehlgeschlagene Dienste belegen weiterhin ihre Plätze; Duplikate verbrauchen keinen weiteren Platz; Lost gibt einen Platz frei. |
| Volle alte Queue | 64 verlorene, noch wartende Ankündigungen können neue Dienste bis zum nächsten Tick verzögern, aber nicht dauerhaft blockieren. |
| Lost vor/während/nach Resolve | Wartende Arbeit wird verworfen; verspätete Erfolge und spätere Ticks holen einen verlorenen Dienst nicht zurück. |
| Lost/Found mit gleichem Namen | Der alte erfolgreiche Callback darf die neue Ankündigung nicht erfüllen. Erst deren eigener Resolve kann Erreichbarkeit setzen. |
| TCP-Ausfall und Rückkehr | Ein bekannter Endpunkt wird ohne zusätzliche Namensauflösung erneut auf tatsächliche TCP-Erreichbarkeit geprüft. |
| Close | Beide Discovery-Listener werden gestoppt; Erreichbarkeit und wartende Arbeit enden; späte oder neue Callbacks bleiben wirkungslos. Wiederholtes Close ist zulässig. |

Die drei bestehenden `DruckerEinstellungenTest`-Fälle prüfen ergänzend die
Voreinstellung und die ausdrückliche Immer-anzeigen-Option für PDF und andere
Druckdienste.

## Herkunft des Produktpatches und Gegenprobe

Die Arbeitsbasis ist `e002438e3594f0102c76f7ca9370ab6602b55584`.
Der bereits in #956 übergebene Retry-Patch stammt aus
`0fe9cd51be9d2b5d87c97045a5a380c99eed201d`, Pfad
`patches/open-issue-review-2026-12-05/956-printer-retry.patch`.
Sein unverändert angewandtes Produkt-Postimage hat den Git-Blob
`67b4fdf9442528f5ce54580bcf22487fc4e52c20`; darüber liegt nur die beschriebene
Dispatcher-Injektion.

Die Gegenprobe ersetzt ausschließlich die Produktdatei durch den ursprünglichen
Blob `dc0d73295e15cdc796adb7fab13c3d03dfff9b7a` mit derselben Dispatcher-Injektion.
Die beiden neuen Regressionen für den Retry ohne neue Ankündigung und den alten
Erfolg nach Lost/Found müssen damit fehlschlagen. Anschließend wird die gepatchte
Produktdatei wiederhergestellt und der gezielte Gradle-Lauf erneut ausgeführt.

## Prüfgrenze

Dies sind Gradle-/Robolectric-Hosttests mit kontrollierten NSD-Callbacks und
realem Loopback-TCP. Sie ersetzen keine native mDNS- oder Android-Geräteprüfung,
keine Lastmessung, keinen tatsächlichen IPP-Auftrag und keine PDF-/Druckerabnahme.
Die getrennte physische Abnahme bleibt in #322. Die virtuelle Uhr belegt die
implementierten Fristen, keine garantierte Gerätelatenz unter Last.

## Ausgeführter Nachweis vom 8. Dezember 2026

| Lauf | Tatsächliches Ergebnis |
| --- | --- |
| Erster regulärer Gradle-Lauf | 20 neue Druckersuche-Fälle und 3 bestehende Einstellungstests bestanden; keine Fehler und keine Skips. |
| Originaldatei mit identischer Dispatcher-Injektion | Beide ausgewählten Regressionen scheitern an den vorgesehenen Assertions: zweiter Resolve fehlt (`expected:<2> but was:<1>`); alter Erfolg nach Lost/Found setzt unerlaubt Erreichbarkeit. |
| Wiederhergestellter Patch, Gradle offline und strikt verifiziert | Erneut 23/23 bestanden; 0 Fehlschläge, 0 Fehler, 0 Skips. Gesamter Gradle-Aufruf: 31 Sekunden. |

Verwendet wurden JDK 21.0.13.1, Gradle 9.6.0, AGP 9.5.1, Kotlin 2.4.21,
Compile-SDK 37.2 und Robolectric 4.14.1 mit SDK 35. Produktdatei und Testdatei
hatten vor und nach der Gegenprobe dieselben SHA-256-Werte. Die vollständige
übrige Notes-Testsuite wurde bei dieser gezielten Änderung nicht ausgeführt.

Der [maschinenlesbare Nachweis](DRUCKER-RETRY-ERGEBNIS.json) enthält die
einzelnen JUnit-Fälle, Zähler, Zeiten, beide erwarteten Fehlermeldungen, die
Quellhashes und den Bytevergleich der unveränderten Build-/Gate-Dateien.
Der geprüfte Quellstand liegt auf `work/notes-956-gradle-tests` zur Übernahme
über #956.
