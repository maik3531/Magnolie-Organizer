# #53 / #921 – Aktualitätsprüfung 05.12.2026

**91 offene Issues: 25 mindestens teilweise fachlich neu bewertet, 6 dokumentierte Nachfolgezuordnungen ohne eigene aktuelle Quellprüfung, 60 reine Inventur.** Main `3cd11db95fb31cd51c9a92d773f32ae6f1024765`; Desktop/KDE/Handbuch 2.0.34 und Mac/Tablet 1.0.1 aus v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, direkte Notes 1.0.22 unter v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a. Release-/Asset-/Tagmetadaten frisch gelesen, 0 offene PRs, Seite 2 leer (zum Beginn des Laufs); Store laut #113 in Zertifizierung, F-Droid nicht separat geprüft.

## #53

Vier historische Kommentare und #5/#51/#52/#56/#894/#897 gelesen. #56 Cairo-Fix erhalten, Wetter/KDE-Abhängigkeiten separat abgeschlossen. Keine physische GPU, keine native Ausführung. Historische Wayland-VM 2.0.25: zwölf Ansichtswechsel und 30 s ohne Coredumps laut Kommentar 5891005232, keine physische GPU. Nutzer-Gegenversuch 2.0.24 mit deaktiviertem DMA-BUF nur Eingrenzung, keine Produktlösung.

| Datei | Release-Blob | Main-Blob |
|---|---|---|
| bin/magnolie-organizer | d7ba4fe35bd69e484597151c8bbd1ad126caccba | 68ad61bfb9f2ae0c2c36e1e7cf08d5be415fac0b |
| debian/control | 0859c472b63e56c41935fd9e3f91df2884c4f8fe | identisch |
| magnolie-organizer.desktop | 5a411743b261d974393d5773301219de15ad2e23 | identisch |
| bin/magnolie_crash.py | d8f66b609d2ae4fb9f4fadc76235a6eb1a299fd8 | identisch |
| werkzeuge/appimage_graphics.py | 0af533257286f3170a45f01780feeab18d7b65b2 | identisch |
| pruefungen/test_appimage_graphics.py | 4a5da7f70f341f0b173d72c0037afc3f069dfbd5 | identisch |
| flatpak/io.gitlab.maik3531.MagnolieOrganizer.json | 5a8d3e2a222d52f2f38898989fdc8dc0343f93b6 | dabaccd8fdd9c50ae71b745ca2201673aa62b6b0 |
| debian/tests/gtk-webkit.py | 7227f8afa234df623d8a6d9e157436bdd9887cb4 | 091bc15742bdb542ac7efbb82bb816aa41cbeb8b |

Alle Pfade unter magnolie-organizer/. _grafik_kompatibilitaet_einrichten auf drei Pins (v2.0.25/Tag/main) textgleich; _webkit_einrichten auf Tag/main gleich; kein expliziter web-process-terminated Handler im Hauptprogramm gefunden. Kein nachgewiesener neuer Fehler. Keine neuen Tests, kein Patch auf Verdacht. [Issue](https://github.com/maik3531/Magnolie-Organizer/issues/53#issuecomment-7446740919).

## #921 / #914

Main-Vergleich 76c02c0d→3cd11db9: sechs Dateien, drei Commits, darunter [807b5b0b](https://github.com/maik3531/Magnolie-Organizer/commit/807b5b0b56066f7c6a966554172a0c972fe0e9dd). Diff gelesen: current=retention.require_current statt doppelter native_current; storage_current ohne doppelten current-Aufruf vor guarded read. require_current liefert True oder widerruft/raises, _active_copy_permit ruft current() und prüft Buch/Frist. Neue location_changed-Regression plus book_pause. Dateien bin/magnolie_file_desktop_connection.py Release 16fcf4861dc8c44b6904654fa874d482ee227c10/main 11a2f4cd3e2c2a79c8ba84ce652fa6ddd9685096; pruefungen/test_media_backups.py Release a8e7e30b2565bc7dc63852eb15410de99b51c042/main f4b6355225b0238fcd680dfe8e8748df269f89ed. NativeMediaBackupLocations-Dateiname bei Einzelabruf nicht gefunden (404), deshalb keine vollständige eigene Prüfung des Guard-Pfades. Gemeldeter Vergleich 3,901→2,033 s Backup, 11,782→9,991 s gesamt, 8 Kandidatentests und 2 main-Tests laut [Abschluss](https://github.com/maik3531/Magnolie-Organizer/issues/921#issuecomment-7445552102), nicht selbst ausgeführt. #753 geschlossen, #914 aktive Codex-Nativabnahme, kein neuer Patch oder konkurrierender Lauf. #921 aus offenem Inventar archiviert. #918→#922 laut [Abschluss](https://github.com/maik3531/Magnolie-Organizer/issues/918#issuecomment-7446210216); keine eigene native Abnahme.
