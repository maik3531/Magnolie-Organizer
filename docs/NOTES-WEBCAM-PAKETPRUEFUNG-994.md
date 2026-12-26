# Notes: Webcam-Korrektur am Paket prüfen (#994)

## Zweck und Aussagegrenze

[Issue #994](https://github.com/maik3531/Magnolie-Organizer/issues/994) verlangt
den Nachweis, dass ein echter Medienauftrag auf derselben authentifizierten
WLAN-Verbindung Webcam-Start und -Stop übersteht. Das Original muss bytegleich
bis zu nativem SAVED, Readback und tatsächlichem Worker-END verarbeitet werden.
Eine wiederholte Webcam-Meldung darf keinen zweiten Auftrag erzeugen; ein echter
Medienwiderruf muss weiterhin wirksam sein.

Die Quellkorrektur aus
[PR #993](https://github.com/maik3531/Magnolie-Organizer/pull/993) nimmt allein den
Webcam-Verfügbarkeitsmarker `24` aus dem Vergleich laufender Medienfreigaben.
Die beiden Release-Quelltests prüfen den unveränderten Intent vor und nach ACK,
Webcam-Probe, Stop/Drain, Duplikat und Widerruf auf dem verschlüsselten Reader.
Sie übertragen dabei noch keine Originaldatei. Ihr Erfolg ist deshalb kein
Nachweis einer installierten Paketabnahme.

`tools/notes_webcam_package_check.py` prüft bereitgestellte Pakete, Original- und
Readback-Dateien sowie vorhandene Protokollbelege lesend. Es installiert nichts,
startet keine Verbindung oder Kamera und ändert keine Berechtigung. Der Aufruf
erteilt auch keine Paket-, Geräte- oder Veröffentlichungsfreigabe.

**Die native Ereigniserfassung für #994 ist noch nicht implementiert.** Der
Prüfer unterscheidet deshalb immer zwischen `offline_checks` und
`native_webcam_package_acceptance`. Konsistente Dateien können
`offline_checks=consistent` ergeben; die native Webcam-Paketabnahme bleibt
`blocked`. Ein eingetragenes `native=true`, ein Quelltestbericht oder ein
SAVED-JSON allein kann diese Grenze nicht aufheben.

## Exakte Paketkombination

Für jede Kombination einen eigenen privaten Nachweis führen:

| Kennung | Tatsächlich zu prüfende Installation |
| --- | --- |
| `linux` | Exaktes installiertes Linux-Paket und zugehörige Notes-APK |
| `windows-direct` | Exakter Windows-Direct-Installer und zugehörige Notes-APK |
| `windows-store` | Exaktes installiertes Windows-Store-Paket und zugehörige Notes-APK |

Windows Direct und Store nicht allein aufgrund gemeinsamen Quellcodes
gleichsetzen. Ein Linux-Ergebnis gilt nur für das geprüfte Paketformat. Ein
anderes Paket, ein anderer Quellstand oder andere Build-Optionen erfordern
einen eigenen Nachweis.

Vor dem später ausdrücklich autorisierten nativen Lauf festhalten:

1. Vollständigen Quellstand und eingefrorene Bauquellen der jeweiligen Pakete.
   Die Notes-Quelle muss die Korrektur aus #993 enthalten. Gleiche
   Versionsnummern reichen nicht.
2. SHA-256 und Größe jeder tatsächlich verwendeten APK und jedes
   Organizer-Pakets; Paketidentität, Version und Installationsvariante zusätzlich
   am installierten System erfassen. Der Hash einer Installationsdatei allein
   beweist nicht, welche Anwendung gerade läuft.
3. Notes-Produktionszertifikat gegen einen unabhängig vorgegebenen
   SHA-256-Fingerabdruck prüfen. Der zu prüfende Bericht darf den erwarteten
   Fingerabdruck nicht selbst festlegen. Debug-, Test- oder nachträglich
   umsignierte APKs sind kein Produktionsnachweis.
4. Bauoptionen und reale Fähigkeiten beider Gegenstellen erfassen, insbesondere
   die Notes-Optionen für privaten PC-Videoempfang, Bild-Batch-Empfang und
   Mixed-Vorabfrage. Eine andere Zusammenstellung darf nicht unbemerkt das
   freizugebende Paar ersetzen.
5. Betriebssystem, Android-Version, tatsächliche WLAN-Verbindung, Medienart,
   Übertragungsrichtung und bewusst gewählte Quell-/Zielordner dokumentieren.
   Einen erfolgreichen Bildfall nicht als Video- oder Gegenrichtungsnachweis
   ausgeben.

Die vorhandene Notes-Bindung aus
`magnolie-organizer/werkzeuge/notes_candidate.py` vergleicht den kanonischen
Baunachweis, das Quellarchiv, die aktuelle Quellenprojektion und den tatsächlichen
APK-Hash. `audit()` prüft außerdem Paketkennung, Version, Produktionsmanifest
und Signatur mit `aapt` und `apksigner`. Das Werkzeug verwendet diesen Ablauf;
es erzeugt keinen nachträglichen Baunachweis und baut oder signiert keine APK.

Das ältere private Paar zu
[#914](https://github.com/maik3531/Magnolie-Organizer/issues/914) und #915 wird
durch #994 weder geändert noch nachträglich abgenommen. Der persönliche
Verbindungsabgleich bleibt in
[#992](https://github.com/maik3531/Magnolie-Organizer/issues/992).

## Reproduzierbarer nativer Ablauf

Dieser Abschnitt beschreibt den späteren Lauf mit einer ausdrücklich
freigegebenen Paketkombination. Die Offline-Prüfung führt diese Schritte nicht
aus. Für den Nachweis nur bewusst ausgewählte Testmedien verwenden und die
Belege außerhalb des öffentlichen Repositorys aufbewahren.

### 1. Originalauftrag beginnen

Beide Anwendungen regulär starten und einmalig die tatsächlich benötigten
Medieneinstellungen und Systemrechte einrichten. Quell- und Zielordner getrennt
festhalten. Eine vorhandene Medienfreigabe ist keine Webcam-, Kamera- oder
Mikrofoneinwilligung.

Über den regulären Anwendungspfad einen ausreichend langen echten
Medienauftrag beginnen. Vor dem Webcam-Wechsel müssen Originalauftrag und
authentifizierte Elternverbindung bereits bestehen. Originaldatei, Größe und
SHA-256 sichern; Original-Manifest, Transfer-ID, Auftrags-/Run-ID,
Annahmebeleg und Berechtigungsepoche müssen dem laufenden Auftrag zugeordnet
werden können. Eine erneut begonnene Verbindung ersetzt diese Identität nicht.

### 2. Webcam bewusst starten und stoppen

Während dieses Auftrags die Webcam über die normale Oberfläche bewusst
aktivieren, erforderliche eigene Webcam-/Android-Einwilligungen erteilen und
anschließend wieder stoppen. Die Kameraaktivierung muss tatsächlich stattfinden;
ein geänderter Schalter oder ein Probe-Ergebnis allein belegt das nicht.

Für Start und Stop jeweils vor und nach dem zugehörigen ACK nachweisen:

- Dieselbe authentifizierte Elternverbindung und derselbe originale
  Medien-Intent bleiben erhalten.
- Medienfreigaben und alle nicht zur Webcam-Verfügbarkeit gehörenden
  Capability-Felder bleiben gleich; die Webcam-Änderung ist separat erkennbar.
- Der Medienauftrag wird nicht abgebrochen, neu angelegt oder durch einen
  anderen Auftrag ersetzt.
- Nach Stop ist die Webcam tatsächlich beendet und ihre laufende Arbeit
  abgewickelt; der Medienauftrag bleibt bis zu seinem eigenen Abschluss gültig.

Eine manuelle Bildschirmbeobachtung kann diese genaue Reihenfolge und
Intent-Identität nicht beweisen. Dafür fehlt derzeit der native Collector.
Fehlende Erfassung oder ein zu schnell beendeter Medienauftrag bedeutet
**nicht nachgewiesen**, nicht bestanden. Keine künstliche Paketfreigabe aus
geschätzten Zeitstempeln ableiten.

### 3. Wiederholte Webcam-Meldung

Die bereits beobachtete Webcam-Meldung im dafür vorgesehenen nativen Testpfad
erneut zustellen und die Duplikatbehandlung erfassen. Ein weiteres Umschalten
mit neuer Revision ist kein Ersatz für die Wiederholung derselben Meldung.
Dabei müssen der ursprüngliche Intent, Auftrag und die Elternverbindung
unverändert bleiben. Die authentifizierte Auftragshistorie darf keinen zweiten
Medienauftrag und das Ziel keinen zweiten Payload erhalten.

Auch für diese gezielte Wiederholung besitzt der aktuelle Paketprüfer keinen
nativen Ausführungs-/Erfassungspfad. Den Fall offen lassen, solange dieser
Nachweis fehlt; keine fremden oder selbst erfundenen Nachrichten als
Paketbeleg verwenden.

### 4. Original vollständig abschließen

Den laufenden Originalauftrag regulär abschließen lassen. Folgende Belege
müssen zusammenpassen:

- Ursprüngliches Angebot und Manifest sowie die tatsächliche Annahme mit
  derselben Transfer-ID, Manifest-Prüfsumme, Berechtigungsepoche und Zielbindung.
- `file_transfer.saved` mit genau den ursprünglichen Dateien, Größen,
  SHA-256-Werten und nativen Receipt-Verweisen.
- Tatsächlicher Readback der veröffentlichten Zieldatei, bytegleich zum
  Original. Eine lokal kopierte Quelldatei oder ein alter Zielstand ist kein
  Readback des geprüften Laufs.
- Tatsächliches natives END desselben Runs. Ein ACK, eine geschlossene
  Verbindung oder ein angeforderter Abbruch ersetzt kein Worker-END.

Beim vorhandenen Quellprotokoll bezeichnet ein erfolgreich bestätigtes
`end_run` beziehungsweise `end_resume` den Zustand `canceled_held` mit
`source_io_ended=true` und `run_ended=true`. Diese protokollierte Bezeichnung
nicht in einen erfundenen Abschlusszustand umschreiben. Ein erneuter Lauf mit
anderen IDs darf fehlende Abschlussbelege des Originals nicht ersetzen.

### 5. Tatsächlichen Medienwiderruf prüfen

Für den Widerruf einen eigenen, klar getrennten laufenden Medienauftrag
verwenden. Eine echte, für diesen Auftrag erforderliche Medienfreigabe oder
das entsprechende Android-Systemrecht bewusst entziehen. Den
Widerrufszeitpunkt, die betroffene Berechtigung und das reale Ende der Arbeit
erfassen. Die alte Freigabe darf durch einen späteren Webcam-Status oder die
Wiederholung einer alten Nachricht nicht wieder wirksam werden.

Ab dem wirksamen Widerruf darf der alte Auftrag keine neuen Datenoperationen
mehr erhalten; diese Wirkung bereits vor dem zugehörigen ACK nachweisen.
Noch auslaufende native Arbeit und ihr tatsächliches END
getrennt nachweisen. Bereits vorher rechtmäßig gespeicherte Originale nicht
als Verstoß werten und nicht für den Test löschen. Die Medienfreigabe darf
weiterhin keine Kamera-/Mikrofonberechtigung erzeugen.

## Vorliegende Dateien prüfen

Eine unvollständige Eingabevorlage auf der Standardausgabe anzeigen:

```bash
python3 tools/notes_webcam_package_check.py --template
```

Die Vorlage enthält bewusst `null` für unbekannte Hashes, Größen, Identitäten
und Erfassungszeiten. Sie enthält keine erfundenen Prüfbelege und besteht die
Prüfung unverändert nicht. `--template` nur allein verwenden; es führt keine
Paketprüfung aus und schreibt keine Datei.

Auf dem Linux-Prüfhost aus dem Repository heraus:

```bash
python3 tools/notes_webcam_package_check.py \
  --evidence /privater/prueflauf/evidence.json \
  --notes-directory /privater/notes-kandidat \
  --certificate-sha256 "ERWARTETER_SHA256_FINGERABDRUCK" \
  --report /privater/prueflauf/pruefbericht.json
```

`ERWARTETER_SHA256_FINGERABDRUCK` durch den bekannten 64-stelligen Hexwert
ersetzen. Bei Bedarf vorhandene Werkzeugpfade mit `--aapt` und `--apksigner`
angeben. `--report` legt ausschließlich eine neue Datei an; vorhandene Dateien
werden nicht überschrieben. Ohne diese Option erscheint der Bericht nur auf
der Standardausgabe. Keine Werkzeuge, Gerätefreigaben oder Pakete werden durch
diesen Aufruf installiert.

`--notes-directory` bezeichnet den bereits vorhandenen, kanonisch erzeugten
Notes-Kandidaten mit APK, passendem Quellarchiv und Baunachweis. Fehlende oder
abweichende Dateien nicht durch selbst verfasste Provenienz ersetzen. Das
Belegformat `magnolie-notes-webcam-package-994-v1` verwendet diese Struktur:

| Ebene | Pflichtfelder und Bedeutung |
| --- | --- |
| Wurzel | `schema`, `notes_apk_sha256`, `notes_source_sha256`, `platforms` |
| `platforms` | Genau je ein Datensatz für `linux`, `windows-direct`, `windows-store` |
| Plattformdatensatz | `platform`, `organizer_package`, `installed_identity`, `transfer` |
| `transfer` | `origin`, `direction`, `transport`, `session_sha256`, `sender_id`, `receiver_id`, `media_type`, `offer`, `acceptance`, `saved`, `files`, `source_end` |
| Datei in `files` | `file_id`, `original`, `readback`; genau die Dateien des Originalmanifests |
| Dateiverweis | `file`, `sha256`, `bytes`; Pfad relativ zum Belegverzeichnis, tatsächlicher SHA-256 und tatsächliche Größe |
| Nachrichtenverweis | Dateiverweis plus `captured_ms`; verweist auf die vollständige originale JSON-Protokollnachricht |

Alle Pflichtfelder müssen vorhanden sein; nur ausdrücklich optionale Inhalte
dürfen `null` sein. `installed_identity` ist optional und verweist gegebenenfalls
auf eine separat erfasste Installationsauskunft. Der Prüfer bestätigt für diese
Datei ausschließlich die Integrität, nicht die tatsächliche Installation.
Auch bei Organizer-Paketen prüft er Dateiintegrität und zum Plattformnamen
passende Dateiendung; er ersetzt keine native Windows-Signatur- oder
Installationsprüfung.

`origin` ist `operator-capture` oder für ausdrücklich künstliche Tests
`synthetic-fixture`. `direction` ist `notes-to-organizer` oder
`organizer-to-notes`, `transport` ist `wifi`, `media_type` ist `images` oder
`video`. Jede Plattform benötigt eine eigene aufgezeichnete
`session_sha256`; dieser eingetragene Wert allein authentifiziert keine
Verbindung. Sender und Empfänger müssen zum Originalmanifest passen.

`offer`, `acceptance` und `saved` sind Nachrichtenverweise. Die Bytefolgen der
referenzierten Dateien werden vollständig geprüft und anschließend mit den
vorhandenen Protokollparsern ausgewertet. `captured_ms` bezeichnet den
historischen Erfassungszeitpunkt in UTC-Millisekunden; die Gültigkeit wird zu
diesem Zeitpunkt geprüft, nicht zum späteren Prüfdatum. Original und Readback
müssen getrennte reguläre Dateien sein; dieselbe Datei oder ein Hardlink darauf
ist kein zulässiges Paar. Absolute Pfade, `..` und Symlinks werden abgewiesen.

`source_end` ist optional und bleibt ohne vollständigen Beleg `null`. Die
implementierte zusätzliche Konsistenzprüfung gilt ausschließlich für
`notes-to-organizer`. Hier enthält `source_end` genau vier Nachrichtenverweise:
`offer_request`, `offer_result`, `end_request`, `end_result`. Sie müssen
zusammengehörige rohe Anfragen und Antworten mit identischem Run, erwarteter
Version und passendem Originalangebot enthalten. Bei `organizer-to-notes`
bleibt `source_end=null`; dessen native Quellabwicklung ist ein anderer Pfad.
Auch ein konsistentes Notes-END ergibt nur
`source_end_wire_consistency=consistent_historical_wire_metadata`, keine
bestätigte native Worker-Abwicklung. Fehlender Capture bleibt ausdrücklich
als `missing_native_capture` sichtbar.

Die beigefügten Regressionstests verwenden synthetische Beispiele. Sie prüfen
den Validator und sind kein Nachweis eines Paketlaufs.

| Exitcode | Bedeutung |
| --- | --- |
| `0` | Nur `--template`: Vorlage ausgegeben, keine Prüfung ausgeführt |
| `1` | Eingabe, Datei-/Paketprüfung oder Berichtserstellung fehlgeschlagen |
| `2` | Ungültiger Aufruf oder fehlende Pflichtargumente |
| `3` | Offline-Belege konsistent; native Webcam-Paketabnahme weiterhin blockiert |

Ein Prüflauf liefert deshalb auch bei konsistenten Dateien keinen Exitcode `0`.
Eine CI darf Exitcode `3` nicht als Freigabe behandeln.

Der Bericht muss erkennen lassen, welche Dateien und Belege tatsächlich
geprüft wurden, welche Prüfungen scheiterten und welche nativen Nachweise
weiterhin fehlen. Ein konsistenter Offline-Bericht schließt #994 nicht und
berechtigt nicht zur Veröffentlichung.

## Nachweisquellen und verbleibende Erfassungslücke

| Quelle | Bedeutung |
| --- | --- |
| `magnolie-notes/app/src/test/java/io/gitlab/maik3531/magnolienotes/telefon/PhoneWebcamWerkDispatchTest.kt` | Quelltest von #993; noch kein tatsächlicher Dateitransfer |
| `magnolie-organizer/bin/magnolie_file_saved_message.py` | Strenger Parser für SAVED und dessen Bezug zum Originalmanifest |
| `magnolie-organizer/bin/magnolie_file_sources.py` | Strenger Parser für Run-Ergebnisse und tatsächliches END |
| `magnolie-organizer/bin/magnolie_transfer_job_index.py` | Geschützte lokale Speicherbelege und nativer Ziel-Readback unter Linux |
| `magnolie-organizer-windows/DeviceFileReceiveReceipts.cs` | Geschützte Annahme-, SAVED- und Source-END-Belege unter Windows |
| `magnolie-organizer-windows/DeviceFileReceiveJob.cs` | Authentifizierte native Auftragshistorie und aktive Aufträge |
| `magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/telefon/NativeGalleryFileRuntime.kt` | Native Verbindung, unveränderter Intent, Originalpublikation und Readback unter Notes |

Diese internen Belege besitzen bisher keinen vollständigen, allgemein
nutzbaren Export für #994. Die übliche Entwicklerdiagnose enthält nur
Verbindungsstufen; sie liefert keine lückenlose Medien-/Webcam-Ereignisfolge.
Ein späterer Collector muss die tatsächlichen Anwendungseigentümer unter den
bestehenden Sperren beobachten, vorhandene Belege zuordnen und fehlende
Ereignisse sichtbar machen. Er darf keine Rechte erteilen, keinen Ersatzauftrag
anlegen und keine Schlüssel exportieren.

`magnolie-notes/werkzeuge/installed-smoke.sh` ist kein lesender Collector:
Es installiert beziehungsweise deinstalliert Pakete und verändert
Testberechtigungen. Der normale Instrumentation-Runner führt ohne eigenen
gezielten Modus andere Tests aus. Beide dürfen nicht als automatische
Nebenwirkung der Paketbelegprüfung verwendet werden.
