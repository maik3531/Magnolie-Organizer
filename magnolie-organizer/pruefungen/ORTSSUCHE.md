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
