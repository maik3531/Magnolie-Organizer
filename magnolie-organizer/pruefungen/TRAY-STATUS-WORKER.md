# Linux-Tray ohne blockierenden Bluetooth-Bericht (#896)

Der GTK-Tray fragt weder den vollständigen Telefonbericht noch den Daemon
synchron ab. Ein passives, schmales Statusabbild liest im Hintergrund die
vorhandenen Partner, Medienaktivitäten und den KDE-Connect-Verbindungsstand.
Pro Fenster laufen höchstens eine Abfrage und eine vorgemerkte Wiederholung.
Nur zum aktuellen Indikator, Telefonbesitzer und Sperrzustand gehörende
Antworten werden in GTK übernommen. Die Menüverbindung wird vor einer Aktion
erneut am selben Besitzer geprüft. Der lokale, nicht blockierende
Synchronisationszähler behält seinen unabhängigen Aktualisierungspfad.

Der vollständige Telefonbericht für die Oberfläche verwendet einen separaten
Hintergrundauftrag. Die Bluetooth-Erkennung einschließlich Zeitlimit,
Berechtigungen und Transport bleibt unverändert. Der Daemon liefert das
passive Statusabbild über einen eigenen, auf eine Sekunde begrenzten Aufruf;
ein nicht erreichbarer oder älterer Daemon ergibt keinen vorgetäuschten
Online-Zustand und löst keinen vollständigen Bericht im Tray aus.

## Reproduzierbare Quellprüfung

Vom Repository-Stamm mit Python, PyGObject, GdkPixbuf und pytest:

```sh
python3 -m pytest -q -s magnolie-organizer/pruefungen/test_tray_status_worker.py
python3 -m pytest -q \
  magnolie-organizer/pruefungen/test_tray_connection_icons.py \
  magnolie-organizer/pruefungen/test_tray_media_activity.py \
  magnolie-organizer/pruefungen/test_phone_status_failure.py
```

Der Zeitlimit-Test startet den unveränderten Bluetooth-Unterprozessaufruf mit
einer künstlich nicht antwortenden `bluetoothctl`-Datei. Er prüft auf der
echten GLib-Schleife beide KDE-Zustandswechsel, laufende Herzschläge, das
Telefonmenü und die getrennte Fertigstellung des vollständigen Berichts.
Die KDE-Gegenstelle ist dabei simuliert. Weitere Tests prüfen Aufrufbündelung,
Besitzerwechsel, Sperre und das Verwerfen verspäteter Ergebnisse beim Schließen.

## Native Gegenprobe vor einer Paketfreigabe

Mit der später gebauten Datei auf Plasma Wayland denselben Ablauf wie in
[#896](https://github.com/maik3531/Magnolie-Organizer/issues/896#issuecomment-7346095253)
wiederholen. Auch bei weiterhin auslaufender Bluetooth-Abfrage die
unveränderte Testumgebung nicht mit einer globalen Bluetooth-Änderung
korrigieren. Verbinden und Trennen mit echtem KDE Connect ausführen und
Plasma-`GetAll`-Antwort, GTK-Herzschlag, sichtbares Symbol (neutral → gelb →
neutral), vorhandene Telefonmenüeinträge und reguläres Schließen zuordnen.
Wenn der Hintergrunddienst aktiv ist, denselben Test mit zusammenpassendem
GUI- und Daemon-Stand wiederholen. Keine Freigabe aus der Hostprobe ableiten.
