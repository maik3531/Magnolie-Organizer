# Linux #753/#935: Fotoempfang und lokalen Backupabschluss messen

Diese ausschließlich testseitige Diagnose misst den synthetischen automatischen
WLAN-Fotoempfang mit dem Original-Worker. Sie ändert weder Produktcode noch
Freigaben, Protokollfristen, Speicherbelege oder Dauerhaftigkeitsprüfungen.
Die Erweiterung für #935 trennt den bestätigten Quellenabschluss vom
anschließenden lokalen Backup und dessen wiederholten Schutzprüfungen. Die
bereits übernommene Entfernung doppelter Prüfungen aus #921 bleibt bestehen.
Das bisherige `ended.wait(12)` bleibt die einmalige Ereignisfrist. Ein Timeout
bleibt ein fehlgeschlagener Test; kein zusätzlicher Übertragungsversuch wird
für den Bericht gestartet.

## Ausführen

Im Repository-Hauptverzeichnis, mit den bestehenden Python-Testabhängigkeiten
(insbesondere pytest, cryptography und Pillow):

```bash
python3 -m pytest -q -p no:cacheprovider \
  --photo-receive-timing=/tmp/magnolie-935.json \
  'magnolie-organizer/pruefungen/test_media_support_draft.py::test_actual_reader_joins_only_original_wlan_after_acks_and_never_uses_outbox[wifi-phone_to_pc-images-True]'
```

Das Ausgabe-Elternverzeichnis muss existieren. Für jeden getrennten Lauf eine
eigene Datei verwenden. Den Diagnosefall isoliert und ohne parallele pytest-
Worker ausführen. Ohne `--photo-receive-timing` werden keine Methoden umhüllt und
keine Diagnose-Datei erzeugt. Die Option erfasst ausschließlich die oben
bezeichnete automatische Bildvariante; andere Parametervarianten bleiben ohne
Messung.

Der JSON-Bericht wird auch bei einer normalen Assertion-Verletzung geschrieben.
Ein Prozessabbruch wie SIGKILL kann die spätere Dateiausgabe verhindern.
Die unveränderte Vergleichsmessung erfolgt mit demselben Befehl ohne die Option.

Die Recorder- und Verdrahtungstests können getrennt ausgeführt werden:

```bash
python3 -m pytest -q -p no:cacheprovider \
  magnolie-organizer/pruefungen/test_photo_receive_timing.py
```

## Messfenster und Ereignisse

Die monotone Uhr `perf_counter_ns` ist von den Protokolluhren unabhängig.
Die Messung beginnt unmittelbar vor dem Senden der lokalen Dateifreigabe-
Kontrollnachricht im bereits vorbereiteten Fixture. Damit sind automatische
Anlaufzeit und die ersten Status-/Discovery-Schritte enthalten. Die Zeitmarke
`deadline_wait_started` bezeichnet den Beginn der weiterhin zwölf Sekunden
langen Ereigniswartephase. `wait_elapsed_ns` ist deren beobachtete Dauer bis zum
Snapshot; nach einem Timeout kann die Prozessplanung diesen Zeitpunkt geringfügig
hinter die nominelle Grenze verschieben.

Unmittelbar nach Rückkehr von `ended.wait(12)` werden Phasen, Ereigniszähler und
Zeitmarken unter demselben Recorder-Lock eingefroren, vor der Assertion und vor
dem Aufräumen des Fixtures. Spätere Saved-/End-Ereignisse und Aufräumarbeiten
verändern diesen Beleg nicht. Erst nach dem Testablauf wird JSON geschrieben.
Der Recorder ruft für den Snapshot keine produktiven Status-, Fortschritts-
oder Berechtigungsfunktionen auf und wartet auf keinen Produkt-Lock.

| Feld | Bedeutung |
| --- | --- |
| `format`, `issue`, `related_issues` | Berichtsversion `2`, Messaufgabe `935`, zugehörige Vorarbeiten `[753, 921]`. |
| `checkpoint_reached` | Die ursprüngliche Ereigniswartephase wurde ausgewertet. Bei früherem Abbruch: `false`. |
| `deadline_event` | Stets `activity_ended`: die beobachtete Ereignisfrist gilt für das Ende der Aktivitätsanzeige. |
| `deadline_met` | Rückgabewert der ursprünglichen Warteprüfung; bei früherem Abbruch `null`. Kein allgemeiner Empfangs-Erfolgsstatus. |
| `automatic_mode` | Automatischer Modus war am Anfang der Warteprüfung gesetzt. |
| `chunk_requests`, `saved_messages` | Vom synthetischen Telefon vor dem Snapshot erfasste Chunk-Anforderungen und Saved-Nachrichten. |
| `end_requests` | Vom synthetischen Telefon empfangene `end_run`-/`end_resume`-Anforderungen. |
| `end_responses_dispatched` | END-Antworten, deren synchroner `send`-/Dispatch-Aufruf auf der Gegenstellenseite zurückgekehrt ist. |
| `source_end_confirmed` | Rückkehr des Original-Workers aus `_end_source` mit `run_ended is True`. |
| `backup_started`, `backup_returned` | Aufrufe beziehungsweise normale Rückkehr der lokalen Backupschleife `_backup_completed_versions`. |
| `peer_errors` | Vor dem Snapshot im synthetischen Gegenpart erfasste Fehler, ohne Fehlertext. |
| `activity_started`, `activity_ended` | Bis zum Snapshot erfasste Aktivitätsereignisse. |
| `status_requests`, `discover_requests` | Bis zum Snapshot erfasste Metadatenanforderungen. |
| `timing.marks_ns` | Erster erfasster Zeitpunkt jeder konstant benannten Marke relativ zum Messstart. |
| `timing.active_spans` | Beim Snapshot noch laufende gemessene Aufrufe, mit anonymer Threadspur und Schachtelungstiefe. |

Die END-Marken bezeichnen verschiedene Grenzen: `end_request` ist der Empfang
der Anforderung beim synthetischen Telefon; `end_response_dispatched` entsteht
erst nach dem synchronen Senden und Verarbeiten der Antwort; erst
`source_end_confirmed` bestätigt zusätzlich, dass der Worker sein Originalergebnis
mit `run_ended is True` zurückerhalten hat. Gegenstelle und Worker laufen auf
verschiedenen Threads. Der Worker kann deshalb seine Bestätigungsmarke schon
setzen, bevor der Gegenstellen-Thread nach dem zurückgekehrten Dispatch seine
Marke schreibt. Kleine Umkehrungen dieser beiden Zeitmarken belegen keinen
Protokollfehler und dürfen nicht als negative Transportdauer ausgewertet werden.

`backup_started` und `backup_returned` zählen Schleifenaufrufe, keine Dateien
oder gespeicherten Versionen. Eine solche Schleife kann ohne zu sichernde
Version zurückkehren. Bei einer Exception fehlt ihr Rückkehrereignis, auch wenn
der zugehörige Span unter `completed` mit einem Fehler gezählt wird. Ebenso
fehlt die Rückkehr im eingefrorenen Bericht, wenn sie erst nach dem Prüfpunkt
eintritt. Die Marke allein ist daher kein Nachweis einer gespeicherten Sicherung;
dafür sind die Originalassertionen und gegebenenfalls die getrennten
Backup-/Rückleseprüfungen maßgeblich. Alle Marken in `timing.marks_ns` halten nur
das erste Ereignis fest; `timing.events` enthält die jeweiligen Gesamtzahlen.

`deadline_met: true` kann auch bei einem gehaltenen oder fehlgeschlagenen Auftrag
auftreten. Erst die weiterhin vorhandenen Testassertionen belegen `complete`,
die Originalbytes, genau eine Übertragung/einen Saved und den Schutz der lokalen
Bearbeitung beim anschließenden Wiederholungslauf. Den pytest-Ausgang deshalb
immer zusammen mit dem Bericht aufbewahren.

## Phasen lesen

Der Bericht trennt Annahme und Review, Chunk-Anforderung/-Verarbeitung,
Veröffentlichung, Speicherbeleg, Mapping-Commit und Empfangsabschluss. Dazu
kommen wiederholte Bindungs-, Präferenz-, Mapping- und Katalogprüfungen sowie
die Warte-/Aufrufschleife des Workers und Lesen/Senden/Warten des synthetischen
Telefons. `preferences.sync` und `mappings.sync` messen die originalen `_sync`-
Aufrufe getrennt; der globale `os.fsync`-Aufruf wird nicht ersetzt.

Für den Abschnitt nach SAVED kommen folgende feste Phasen hinzu:

| Phasen | Gemessene Grenze |
| --- | --- |
| `worker.end_source` | Originaler Quellenabschluss einschließlich seiner Anforderungen, Antworten und Wartearbeit. |
| `worker.backup_completed_versions` | Gesamter lokaler Abschluss der vorgemerkten Backupversionen. |
| `backup.init`, `backup.save`, `backup.close` | Öffnen/Anlegen, `save_from_mappings` und Schließen der lokalen Sicherung. |
| `backup.locations_init`, `backup.locations_read`, `backup.locations_choose` | Sicherungsziel öffnen, geschützt lesen und gegebenenfalls die ursprüngliche Auswahl registrieren. |
| `backup.current`, `backup.native_guard`, `backup.copy_permit_current`, `worker.require_book` | Aufrufe der unveränderten Sicherungs-, Kopierpermit- und Buchprüfungen. |
| `retention.saved_book_version`, `retention.read`, `retention.book_file` | Gespeicherten Buchstand und Aufbewahrungszustand über die Originalmethoden prüfen. |
| `backup.catalog_verify`, `backup.record`, `backup.commit`, `backup.native_owner` | Katalogprüfung, Datensatzlesen, Commit und bestehende native Eigentumsbindung. |
| `backup.verify_raw`, `backup.copy_unique`, `backup.object_verify` | Originalbytes prüfen, kopieren und Sicherungsobjekt rückprüfen. |
| `backup.codec_verify_raw` | Im Codec selbst aufgerufene Raw-Prüfung, insbesondere innerhalb von `copy_unique`. |

Die Kontextmanager `backup.operation`, `backup.saved_file`,
`mappings.saved_record_lease` und `backup.active_copy_permit` erscheinen jeweils
mit den Endungen `.enter` und `.exit`. Gemessen werden die tatsächlichen
Originalaufrufe von `__enter__` und `__exit__`, einschließlich darin liegender
Prüfungen oder Wartearbeit. Der dazwischen laufende `with`-Block wird nicht
diesem Eintritt oder Austritt zugeschlagen. Ein aktives `.enter` kann damit
beispielsweise einen noch laufenden Lease-Eintritt sichtbar machen; ein bereits
abgeschlossener `.enter` sagt nichts über die spätere Dauer des geschützten
Blocks aus. Rückgabewerte, Fehler und die Behandlung einer Exception durch
den Original-Kontextmanager bleiben erhalten.

Die Funktionsmessungen ersetzen nur die genannten Aliasse in den Backup- und
Codec-Modulen. Die zusätzliche `backup.codec_verify_raw`-Phase macht die
innerhalb von `backup.copy_unique` verschachtelte Prüfung sichtbar. Ihre Zeit
ist bereits in der inklusiven Kopierzeit enthalten. Es gibt keine globalen
Dateisystem-, SQLite- oder Socket-Hooks.

Pro Phase stehen `started`, `completed`, `errors`, `active`, `inclusive_ns`,
`exclusive_ns` und `max_ns` zur Verfügung. Die Zeitwerte enthalten abgeschlossene
Aufrufe sowie die bis zum Snapshot abgeschnittenen Anteile aktiver Aufrufe.
`completed` zählt dagegen nur tatsächlich zurückgekehrte Aufrufe, einschließlich
der mit Exception beendeten. `errors` zählt Exceptions ohne Typ oder Inhalt.
Das bedeutet nicht automatisch einen fehlgeschlagenen Transfer: Bei einem neu
angelegten, noch leeren Backupobjekt kann `backup.verify_raw` zunächst die
erwartete Exception werfen, die der Originalcode abfängt, bevor er die Bytes
kopiert. Ob der gesamte Auftrag erfolgreich war, beurteilen die unveränderten
Testassertionen, nicht die Summe dieser Fehlerzähler.

**Inklusive Zeiten nicht addieren:** Eine Präferenzlesung kann innerhalb einer
Bindungsprüfung und diese innerhalb der Veröffentlichung liegen. Exklusive Zeit
zieht direkt verschachtelte gemessene Aufrufe desselben Threads ab. Sie enthält
weiterhin ungemessene Arbeit, Wartezeit und Messaufwand. Auch exklusive Zeiten
paralleler Threads dürfen nicht als Gesamt-Wandzeit addiert werden.
`worker.wait_and_call` umfasst ausdrücklich auch seine Predicate-Aufrufe, nicht
nur passives Warten. Ein aktives `peer.wait_readable` nach erfolgreichem Abschluss
ist das normale Warten des synthetischen Telefons auf weitere Nachrichten.

## Einen Halt am 12-Sekunden-Prüfpunkt auswerten

1. `checkpoint_reached`, `deadline_met` und `wait_elapsed_ns` zusammen mit dem
   pytest-Ausgang lesen. Ein früherer Abbruch mit `checkpoint_reached: false`
   und `deadline_met: null` ist kein ausgewerteter 12-Sekunden-Timeout. Die
   gesamte Messdauer beginnt vor der Wartephase; sie darf nicht unmittelbar
   mit den zwölf Sekunden verglichen werden.
2. `saved_messages`, `end_requests`, `end_responses_dispatched` und
   `source_end_confirmed` unterscheiden. Ein SAVED allein belegt noch kein
   bestätigtes END. Fehlt bei der Momentaufnahme die worker-seitige Bestätigung,
   darf die restliche Zeit nicht allein dem lokalen Backup zugeschrieben werden.
3. Bei bestätigtem END `backup_started`, `backup_returned` und
   `activity_ended` ansehen. Eine begonnene, noch nicht zurückgekehrte
   Backupschleife grenzt die offene Phase ein. Ob sie gerade in Einrichtung,
   Kopie, Prüfung oder Commit arbeitet, zeigen erst ihre Unterphasen.
4. `timing.active_spans` nach `lane` und `depth` lesen. Innerhalb derselben
   anonymen Threadspur den tiefsten aktiven Aufruf unter
   `worker.backup_completed_versions` beziehungsweise `backup.save` betrachten.
   `elapsed_ns` ist dessen bisherige Laufzeit, `self_ns` der Anteil ohne
   verschachtelte gemessene Aufrufe. Auch beim Prüfstopp aktive `.enter`- und
   `.exit`-Phasen sind aussagekräftig. Ein tiefster aktiver Aufruf belegt den
   aktuellen Messort, noch nicht die Ursache des gesamten Zeitverlusts.
5. Zusätzlich in `timing.phases` die Aufrufzahlen und Dauern von
   `backup.locations_read`, `backup.copy_permit_current`, `worker.require_book`
   und `retention.saved_book_version` mit Kopier-, Prüf- und Commitphasen
   vergleichen. Viele kurze Schutzprüfungen können zusammen Zeit beanspruchen;
   ein hoher Zähler allein belegt aber weder unnötige Aufrufe noch eine
   zulässige Entfernung. Die aggregierten Zähler umfassen das gesamte
   Messfenster, auch Aufrufe außerhalb der Backupschleife. Unterphasen und
   übergeordnete Phasen nicht doppelt summieren.
6. Bericht, Quellpin, Testausgang und Prüfbedingungen zusammen festhalten.
   Vergleichsläufe mit und ohne Messoption unter denselben Bedingungen
   getrennt ausweisen. Ein späterer erfolgreicher Abschluss während des
   Aufräumens macht den eingefrorenen roten Prüfpunkt nicht grün.

Die Messung hat eigenen Aufwand und liefert keine automatische Ursachenanalyse.
Ein grüner Lauf auf einem anderen Dateisystem widerlegt eine frühere
Fristüberschreitung nicht. Die 12-Sekunden-Prüfung, Protokollgrenzen sowie Buch-,
Ziel- und Widerrufsprüfungen werden für die Diagnose nicht verlängert oder
abgeschwächt. Dieser synthetische Test ist keine native Geräteabnahme und
erklärt ohne weiteren Nachweis nicht den getrennten Archivhalt aus #933.

Es werden nur konstante Labels, Zähler, monotone Dauern und die genannten
booleschen Prüfergebnisse gespeichert. Pfade, Gerätekennungen, Foto-Inhalte,
Schlüssel, Argumente, Rückgabewerte und vollständige Fehlermeldungen bleiben
außerhalb des Berichts.
