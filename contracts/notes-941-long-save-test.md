# Notes #941 – Test für ausbleibendes SAVED nach der Veröffentlichung

## Zweck und Quellbasis

Dieser Testpatch gehört zu [#941](https://github.com/maik3531/Magnolie-Organizer/issues/941).
Ausgangsbasis ist `main` auf
`e002438e3594f0102c76f7ca9370ab6602b55584`.
Die Paketabnahme bleibt in
[#914](https://github.com/maik3531/Magnolie-Organizer/issues/914).

Der Test unterscheidet drei Aussagen, die im Empfangspfad getrennt gelten:

1. Das vollständige Original ist als MediaStore-Zeile veröffentlicht.
2. Der exakte SAVED-Umschlag ist dem Original im geschützten Journal zugeordnet.
3. Die verschlüsselte SAVED-Ausgabe ist tatsächlich abgeschlossen.

Eine veröffentlichte Zeile allein beweist weder den geschützten SAVED-Beleg
noch dessen Ausgabe. Auch der lokale Worker-Abschluss ist keine bilaterale
Bestätigung des gesamten Medienabgleichs.

## Prüfaufbau

`NativeGalleryIncomingLongSaveTest` verwendet den vorhandenen
`NativeGalleryIncomingRuntimeTest.Harness`. Der Lauf geht durch den echten
`TelefonSecureChannel`, den nativen Dispatcher, den Empfangsworker,
`NativeGalleryIncomingTransfer`, `NativeGalleryIncomingRows` und den
verschlüsselten `PhotoSourceJobIndex`. Das Bildangebot verwendet Format 3,
damit auch `recordIncomingPcSaved()` ausgeführt wird. Ein gewöhnliches
Bildangebot würde diesen geschützten Belegpfad nicht ausreichend prüfen.

Die Android-Providergrenze ist der vorhandene Robolectric-Testprovider mit
echten Dateien und Dateideskriptoren. Er zählt Einfügungen, Schreiböffnungen,
Originallesevorgänge und Veröffentlichungen. Die Tests vergleichen zusätzlich
die vollständigen Originalbytes und deren vollständige SHA-256 und öffnen den
geschützten Index unabhängig erneut.

Für die Fristfälle wird ein gültiges, kurz befristetes Angebot tatsächlich
verschlüsselt empfangen. An der Providergrenze unmittelbar vor bzw. nach
`IS_PENDING = 0` wartet der Test begrenzt bis zum tatsächlichen Fristablauf.
Er verändert weder die Systemuhr noch den produktiven `MAX_TTL_MS` und
manipuliert keine privaten Zeitfelder. Der Vergleich prüft gezielt die
Kopplung der Finalisierung an `acceptance.expires`.

## Acht gezielte Fälle

| Fall | Geprüfte Aussage |
| --- | --- |
| Rechtzeitiger Abschluss | Ein Original; SAVED ist schon vor seiner Ausgabe geschützt gespeichert; anschließend vollständiges, unabhängiges Readback mit passenden Hashes und Belegen. |
| Fristablauf unmittelbar vor Sichtbarkeit | Die Provideroperation veröffentlicht noch das korrekte Original; der Worker meldet `gallery_incoming_transfer_expired`, ohne SAVED-Beleg oder Ausgabe. |
| Fristablauf unmittelbar nach Sichtbarkeit | Derselbe Befund auf der anderen Seite von `IS_PENDING = 0`. |
| SAVED-Ausgabe schlägt fehl | Geschützter Beleg und Original bleiben erhalten; kein beobachteter SAVED-Frame und kein behaupteter Versandabschluss. |
| SAVED-Ausgabe kehrt erst nach Fristablauf zurück | Der Peer hat den exakten Umschlag bereits gesehen, der Worker meldet dennoch keinen Erfolg; dieser bekannte Beleg lässt sich unter frischen Rechten unabhängig rücklesen. |
| Abbruch beim Rücklesen vor Veröffentlichung | Die vollständige Kopie bleibt pending; der belegte I/O-Slot wird erst nach Rückkehr und Schließen des Deskriptors frei. |
| Empfangsrecht nach Sichtbarkeit widerrufen | Die sichtbaren Originalbytes bleiben erhalten, das Journal behält den ungewissen Zustand `publishing`; keine SAVED-Ausgabe. |
| Unbeantwortete Chunk-Anforderung | Der ursprüngliche Zeitrahmen endet mit `gallery_incoming_chunk_timeout`; kein veröffentlichtes Original, kein SAVED, keine Annahme der verspäteten Antwort. |

Die beiden Finalisierungsfälle prüfen zusätzlich die Abweisung des alten
Angebots, den erneuten Versuch desselben PC-Originals mit neuen Transfer-IDs
ohne zweite Zeile und eine absichtlich konstruierte, ungeschützte
SAVED-Nachricht. Letztere muss schon vor einem neuen Provider-Lesezugriff
abgewiesen werden. Alle asynchronen Fälle verlangen das tatsächliche Ende
der lokalen I/O und die korrekte Freigabe des Medien-Slots.

## Bedeutung eines bestandenen Tests

Die Fristfälle sind eine ausführbare Reproduktion des aktuellen Befunds.
Sie erwarten den konkreten Fehler `gallery_incoming_transfer_expired` bei
gleichzeitig unveränderter, einmalig veröffentlichter Originaldatei. Sie
verlangen außerdem, dass weder ein geschützter SAVED-Beleg noch eine
SAVED-Ausgabe oder eine darauf aufbauende automatische Rücklesebestätigung
vorgetäuscht wird.

Ein grüner Testlauf bedeutet deshalb **nicht, dass der Langtransferfehler
behoben ist**. Er belegt die Reproduktion und die geprüften Schutzbedingungen.
Die Produktionsquellen werden durch diesen Patch nicht geändert.

Ein neuer Originalversuch darf nach diesem Zustand keine zweite Zeile
erzeugen. Die derzeitige sichere Abweisung eines solchen Versuchs wird
ausdrücklich nicht als erfolgreicher Abschluss-Retry gewertet.

## Ausgabeausfall und Wiederaufnahme

Bei einem Ausgabefehler nach erfolgreicher SAVED-Persistierung muss die
Originalzeile samt geschützter Zuordnung erhalten bleiben. Der Worker darf
trotzdem keinen abgeschlossenen Versand melden.

Der bestehende frische Readback-Pfad erwartet das **exakte historische
SAVED-JSON** bereits im neuen Request. Ein Test darf intern mitgelesene
Empfänger-Metadaten deshalb nicht als Wissen eines Senders behandeln, der
SAVED nie erhalten hat. Eine Wiederaufnahme mit einem bereits vom Peer
beobachteten SAVED prüft einen anderen Fall als eine vollständig verlorene
Antwort. Ein geändertes Originalangebot oder ein geänderter SAVED-Umschlag
darf keinen geschützten Abschluss ersetzen.

## Ausführen

Im Verzeichnis `magnolie-notes` mit der vorhandenen Projekt-Testumgebung:

```bash
mkdir -p /tmp/opencode  # Elternverzeichnis der vorhandenen Test-Fixtures
./gradlew --offline --no-daemon --dependency-verification strict \
  -PmagnolieFdroid=true :app:testReleaseUnitTest \
  --tests 'io.gitlab.maik3531.magnolienotes.telefon.NativeGalleryIncomingLongSaveTest'
```

Der Aufruf verwendet die Release-Unit-Testvariante mit F-Droid-Schalter
und ohne Produktionssignierschlüssel. Er baut und installiert keine freigegebene APK.
Die Kotlin-Testklasse wird auch vom normalen ungefilterten Unit-Testlauf
erfasst. Fehlende Gradle-/SDK-Abhängigkeiten sind ein blockierter Testlauf,
kein bestandener Test und kein Grund zum Überspringen einzelner Fälle.

## Ausgeführter Prüfnachweis vom 7. Dezember 2026

Die regulären Gradle-Tasks haben die unveränderten Release-Kotlin-/Java-Quellen
und den vollständigen Unit-Test-Quellensatz kompiliert. Nach Einrichtung des
bereits von den vorhandenen Fixtures vorausgesetzten temporären
Elternverzeichnisses bestanden alle **acht neuen Tests**, ohne Fehler und ohne
übersprungene Fälle. Die Suite dauerte **30,790 Sekunden**; Gradle meldete
`BUILD SUCCESSFUL in 44s`.

Zusätzlich bestanden **fünf vorhandene Kontrolltests** für verschlüsselten
Empfang, Bild-Batch, Video-Recovery sowie die alten Angebots-/Readback-Grenzen.
Damit sind **13 ausgeführte Tests, 0 Fehler und 0 übersprungene Tests** belegt.
Der Gegenlauf war wegen der wiederverwendeten Provider- und Recovery-Fixtures
gezielt auf diese Fälle begrenzt.

Verwendet wurden JDK 21.0.13.1, Gradle 9.6.0 und Kotlin 2.4.21 mit SDK 37.2
zur Kompilierung sowie Robolectric 4.14.1 mit API 35 und Native Graphics.
Die Gradle-Abhängigkeitsprüfung blieb strikt; die offizielle Robolectric-
Laufzeit wurde vorab prüfsummengeprüft und lokal bereitgestellt. Produkt-,
Build-, Versions- und Lockdateien sind gegenüber der oben genannten Basis
unverändert.

Der [maschinenlesbare Nachweis](../pruefnachweise/notes-941-long-save-test-2026-12-07/RESULTS.json)
enthält die einzelnen Testergebnisse, Zeiten und SHA-256 der geprüften
Quellen. Daneben liegen die JUnit-Berichte; nur der ausführende Hostname
wurde daraus entfernt.

## Noch erforderliche native Langtransferabnahme

Im geprüften Ausgangsstand fehlt eine ausgehandelte Langtransfer-Fähigkeit.
Zusätzlich zur Annahmefrist besitzt `NativeGalleryIncomingOwner` eine eigene
monotone 60-Sekunden-Grenze. Die kurze Hostprobe ist daher weder ein realer
Transfer über 60 Sekunden noch ein Nachweis einer fortschrittsabhängigen
Lebensdauer.

Nach Umsetzung des eigenständigen Langtransfer-/Abschlussnachweises sind in
der tatsächlichen Android-MediaStore- und Paketabnahme zu prüfen:

- Fortlaufende lokale I/O über das kurze Startfenster hinaus, mit Verzögerung
  auf beiden Seiten des Publikationspunkts: einmaliges Original, vollständige
  SHA-256, geschütztes SAVED, tatsächliche Ausgabe und unabhängiges Rücklesen.
- Tatsächlicher Stillstand sowie Widerruf von Buch, Paarung oder Rechten:
  kein unberechtigter Abschluss; laufende I/O bleibt bis zum echten Ende
  gebunden.
- Vollständig verlorene Abschlussantwort: ein frischer, aktuell berechtigter
  Reader bestätigt ausschließlich den tatsächlich geschützten Abschluss des
  exakten Originals, ohne zweiten Insert oder erneute Veröffentlichung.
- Alte Annahme- und Readback-Angebote behalten ihre kurzen Grenzen gemäß
  [#477](https://github.com/maik3531/Magnolie-Organizer/issues/477).
- Bilaterales END und genaue Bindung an die installierten Paketbytes,
  Versionen und Signaturen gemäß #914.

Der Linux-Befund unter
[#936](https://github.com/maik3531/Magnolie-Organizer/issues/936) ersetzt
diese getrennte Notes-Abnahme nicht.
