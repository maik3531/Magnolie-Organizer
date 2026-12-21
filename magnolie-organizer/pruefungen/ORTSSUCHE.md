# Gerätelokale Freigabe der Umgebungssuche

`PlacePreferences` speichert in `places.json` nur Version, Freigabe, Radius und
Revision. Die Datei (0600) liegt im privaten Konfigurationsverzeichnis (0700),
nicht im Buch. Suchtexte, Ortsangaben und Ergebnisse werden nicht gespeichert.
Der Import des Moduls startet weder eine Suche noch eine Standortbestimmung.

* `read_checked()` unterscheidet den ersten Aufruf von einem Speicherfehler.
  Es legt keine Datei an. `read()` liefert bei einem Fehler den gesperrten
  Standardzustand. `active(revision)` prüft die Freigabe für einen Auftrag.
* Nur bei bewusster erstmaliger Aktivierung einen fehlenden Eintrag mit
  `prepare(missing_only=True)` anlegen. `enable(revision, valid=...)` benötigt
  die ausdrückliche Zustimmung im nativen Dialog. Bei bereits erteilter Freigabe
  auch nach Neustart oder Netzrückkehr **nicht** erneut `enable` aufrufen.
* `set_radius(revision, km, valid=...)` übernimmt die bestehende Freigabe.
  Zulässig sind 1, 5, 10, 25, 50 und 100 km. Eine neue Revision macht ältere
  Aufträge ungültig. Bei `PlaceSettingsChanged` neu lesen, nicht überschreiben.
* Beim Widerruf sofort `block()` und am laufenden Prozess `stop()` aufrufen.
  Danach `revoke()` im Hintergrund ausführen. Bei einem Speicherfehler bleibt
  diese Instanz gesperrt. Den Fehler melden und den Widerruf erneut versuchen:
  Die alte Freigabe kann bei unzugänglichem Speicher auf der Platte bleiben.

Die Verzeichnissperre koordiniert kooperierende Schreiber, auch beim atomaren
Ersetzen. Sie wird während des Dialogs nicht gehalten. Die Revision schützt
nicht vor absichtlicher Manipulation durch denselben Betriebssystemnutzer.
Die vorbereitete Fensteranbindung ist im ausgelieferten Quellstand deaktiviert.

Prüfung im Linux-Quellverzeichnis mit temporären Profilen:
`python3 -IB pruefungen/test_place_preferences.py`

## Linux: vorbereiteter nativer Host

`bin/magnolie_place_host.py` koordiniert Freigabe, Ortung und Transport.
Der Launcher enthält dafür die passive Klasse `OrtssucheNetz`. Sie beobachtet
`Gio.NetworkMonitor` und meldet nur bei verfügbarem Netz und Konnektivität
`FULL` einen Onlinezustand. Ein Fehler gilt als offline. Sie ruft keine
Testadresse auf. Das Fenster erzeugt hier noch keinen Host oder Monitor.

Für die Einbindung gilt:

* `host.unlock()` liefert eine Sitzung. `session.read()` liest die lokale
  Entscheidung. Bei bestehender Zustimmung ist keine Rückfrage erforderlich.
  Nur eine ausdrücklich gewünschte Aktivierung über `session.enable(revision)`
  führt zur lokalen Bestätigung. Beim ersten Einrichten ist die Revision
  `None`. `session.set_radius(revision, km)` behält die Freigabe bei.
  `session.revoke()` sperrt sofort und schreibt den Widerruf auch nach
  `host.close()` zu Ende.
* `session.search()` liefert ein an Sitzung und Revision gebundenes
  `PlaceSearch`-Objekt. `catalog()`, `german_localities()` und
  `worker_range(release, identifier, start, end)` verwenden den isolierten
  `PlaceProcess`. `verify_parts(release, identifier, metadata, trailer)`
  fügt die beiden nativen Footer-Teile im Hintergrund zusammen.
  Erst nach erfolgreicher Prüfung über `verify_parts` oder `verify_footer`
  akzeptiert `worker_ranges(release, identifier, ranges)` zwei bis vier
  aufsteigende, disjunkte Datenbereiche `[start, end)` derselben Datei vor
  dem Footer. Pro Bereich gelten 2 MiB, zusammen höchstens 8 MiB. Jeder
  Bereich zählt einzeln zum Prozessbudget. `handle.stop()` auch bei Erfolg
  aufrufen; das zurückgegebene Future meldet den Prozessabschluss.
* Nur auf ausdrücklichen Wunsch ruft `session.locate()` einmal GeoClue auf.
  Das Ergebnis enthält ausschließlich `lat` und `lon`. Zulässig sind gültige
  Koordinaten mit einem höchstens 120 Sekunden alten Zeitstempel bis zur
  Gegenwart. Es gibt keine Zeitzonenabfrage und keinen Ausweichversuch über
  IP oder Telefon. Der Host speichert die Position nicht.
* Während der Ortung überwacht der Host Freigabe und Frist (drei Sekunden).
  Bei Abbruch signalisiert er `Gio.Cancellable`. Für einen bekannten
  GeoClue-Client versucht er auch dann `Stop` mit eigener Frist von 300 ms
  ohne Dienststart. Wann ein blockierter Aufruf zurückkehrt, hängt von GIO ab.
* Auf dem GTK-Thread nie auf Futures warten. Antworten vor der Übergabe mit
  `reply.current()` und Suchergebnisse mit `handle.current()` prüfen.
  `reply.abort()` betrifft den zugehörigen Auftrag. `session.stop()`,
  Netzverlust und `host.lock()` beenden laufende Datenaufträge. Vor einem
  Buchwechsel die Sitzung sperren. Netzrückkehr startet keine neue Anfrage.

Synthetische Prüfung mit temporärem Profil, simuliertem Netzmonitor,
D-Bus-Ersatz und lokalen Socketpaaren: `python3 -IB pruefungen/test_place_host.py`.

## Linux: deaktivierte WebKit-Brücke

`_ORTSSUCHE_PAKETIERT = False` im Launcher lässt die Brücke auch nach
erfolgreichem Entsperren ausgeschaltet. Es gibt keinen Laufzeitschalter.
Die folgende Beschreibung gilt für die synthetische Prüfung der Anbindung
in `bin/magnolie_place_bridge.py`.

Nur eine vertrauenswürdige, entsperrte WebKit-Ansicht darf die Brücke
öffnen. Neuladen, Profilwechsel, Sperre und Fensterende entwerten die
Sitzung. Bei einem Schreibfehler mit unklarem Buchstand sperrt der
Schreibthread die Sitzung sofort. Vor Auslieferung im GTK-Hauptkontext
prüft das Fenster erneut, ob die Antwort noch gültig ist.

`window.MagnoliePlacesReply` erhält zunächst `ready`, danach bei Änderungen
`connectivity`, jeweils mit `token` (48 kleine Hexzeichen), `seq: 0`,
Ereigniszähler `status` und `online`. Mit `read` kann der Client die
gespeicherte Freigabe und den Radius übernehmen. Das erfordert keine neue
Bestätigung und startet weder Suche noch Ortung.

Eine Anfrage ist ein ASCII-JSON-Text bis 1024 Bytes mit `cmd: "places"`,
`token`, `seq`, `op` und genau den unten genannten Zusatzfeldern. Doppelte
Schlüssel sind unzulässig. `seq` beginnt bei 1 und steigt je Aufruf um
eins bis 2147483647. Nur `ack` verwendet dieselbe Nummer wie die Antwort.
Es ist jeweils ein Aufruf offen. `stop`, `abort` und `revoke` können
laufende Arbeit abbrechen. Ein angenommener Widerruf wird zu Ende geführt.

| `op` | Zusatzfelder | Funktion |
| --- | --- | --- |
| `read`, `revoke` | keine | Gerätestand lesen bzw. Freigabe widerrufen |
| `enable` | `revision` | Aktivierung bestätigen lassen, beim ersten Mal mit `null` |
| `setRadius` | `revision`, `radiusKm` | Radius speichern |
| `locate` | keine | einmalige, ausdrücklich angeforderte Ortung |
| `start` | keine | Katalog und neue Auftragskennung `job` liefern |
| `table` | `job` | optionale UTF-8-Ortstabelle einmal vor den Dateizugriffen abrufen |
| `range` | `job`, `release`, `id`, `start`, `end` | Einzelbereich `[start,end)` bis 4 MiB |
| `footer` | `job`, `release`, `id` | beide nativ empfangenen Footer-Teile prüfen |
| `ranges` | `job`, `release`, `id`, `ranges` | zwei bis vier Datenbereiche derselben geprüften Datei |
| `ack` | `job`, `index`, `receipt` | aktuellen Block quittieren |
| `stop` | `job` | Suchauftrag auch bei Erfolg beenden und Kindprozess einsammeln |
| `abort` | `target` | offenen Aufruf mit Sequenznummer `target` abbrechen |

Der erste `range` einer Datei liest die letzten acht Bytes, der zweite
exakt die zum Pin gehörenden Metadaten. `footer` nimmt keine Bytes aus der
Ansicht an. Erst nach erfolgreicher nativer Prüfung sind Daten vor dem
Footer zulässig. `ranges` enthält aufsteigende, disjunkte `[start,end)`-Paare
bis je 2 MiB und zusammen höchstens 8 MiB. Jedes Paar zählt einzeln gegen
die Grenzen von 256 Abrufen und 64 MiB pro Suche. Es gibt keine Wiederholung
oder Teilliste bei einem Fehler.

Antworten tragen `token`, `seq`, `ok` und bei gebundenen Aufrufen `job`.
Bei Erfolg folgt `value`, bei Fehlern `code` (`OFFLINE`, `TIMEOUT` oder
`UNAVAILABLE`). Für `table`, `range` und `ranges` ersetzen `index` ab 0,
Gesamtlänge `length` in Rohbytes, `last`, `data` (Base64) und `receipt` den
Wert. Nur der erste Bereichsblock enthält `status: 206` und `headers` mit
Content-Length und Content-Range. Bei `ranges` steht dort pro Bereich eine
Headerliste in Auftragsreihenfolge. Die Körper folgen direkt aufeinander;
ein Block darf Bereichsgrenzen überschreiten.

Jeden Block von höchstens 192 KiB Rohdaten einschließlich des letzten
innerhalb von fünf Sekunden mit passender Sitzung, Sequenz, `job`, `index`
und `receipt` quittieren. `job` und `receipt` sind getrennte zufällige
Kennungen mit je 32 kleinen Hexzeichen. Die Gesamtfrist von 60 Sekunden
läuft während der Quittierungen weiter. Bei Abbruch oder Fristablauf
alle Fragmente verwerfen.

Prüfung mit simuliertem Fenster und lokalen Socketpaaren:
`python3 -IB pruefungen/test_place_bridge.py`.
