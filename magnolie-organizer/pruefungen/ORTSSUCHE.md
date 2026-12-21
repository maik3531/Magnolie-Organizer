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
Die Einbindung in das Anwendungsfenster erfolgt getrennt.

Prüfung im Linux-Quellverzeichnis mit temporären Profilen:
`python3 -IB pruefungen/test_place_preferences.py`

## Linux: vorbereiteter nativer Host

`bin/magnolie_place_host.py` koordiniert Freigabe, Ortung und Transport.
Der Launcher enthält dafür die passive Klasse `OrtssucheNetz`. Sie beobachtet
`Gio.NetworkMonitor` und meldet nur bei verfügbarem Netz und Konnektivität
`FULL` einen Onlinezustand. Ein Fehler gilt als offline. Sie ruft keine
Testadresse auf. Das Fenster erzeugt hier noch keinen Host oder Monitor.

Für eine spätere Einbindung gilt:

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
