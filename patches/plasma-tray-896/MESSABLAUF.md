# Plasma Wayland · Antwortzeit des Organizer-Trays (#896)

Beim früheren Lauf unter Kubuntu 26.04 / Plasma 6.6.4 kamen die passenden
StatusNotifier-Antworten beim Verbinden nach 11,15 s, beim Trennen nach
9,05 s. Diese Messung erfasst parallel GTK und den Sitzungsbus. Beide
Prozesse verwenden im selben Gast `time.monotonic_ns()`. Die Zeitstempel
des Beobachters geben den Eingang bei diesem Prozess an.

## Aufzeichnen

1. Den gepatchten Linux-Organizer in derselben Plasma-Benutzersitzung wie
   plasmashell verwenden. Commit, Paketprüfsumme, Plasma-/KDE-Connect-Version
   und Sitzungsart notieren. Den Organizer regulär beenden, auch im Tray.
   Bei einer bereits laufenden GUI übernimmt die Einzelinstanz den Aufruf.
2. In Bash einen eigenen Messordner im Laufzeitverzeichnis anlegen und
   den gepatchten Organizer starten. Für einen gültigen Lauf muss
   `gtk.jsonl` neu sein. Das Programm erstellt diese Datei mit Modus 0600.
   Ein bereits vorhandenes Ziel oder ein Schreibfehler schaltet die Messung ab.

   ```bash
   messordner=$(mktemp -d "${XDG_RUNTIME_DIR:?}/magnolie-tray-XXXXXX")
   MAGNOLIE_TRAY_TRACE="$messordner/gtk.jsonl" magnolie-organizer &
   ```

3. Auf das neutrale Symbol und mindestens eine Zeile `gtk.heartbeat` in
   `gtk.jsonl` warten. Im selben Terminal aus dem Quellverzeichnis
   `magnolie-organizer` den Beobachter starten. Er benötigt PyGObject (Gio)
   und die Berechtigung zum passiven Beobachten des eigenen Sitzungsbusses.

   ```bash
   set -o pipefail
   /usr/bin/python3 pruefungen/tray_statusnotifier_trace.py --seconds 120 | tee "$messordner/bus.jsonl"
   ```

   Bei mehreren Einträgen oder generischem Item-Pfad den registrierten
   Organizer-Eintrag ermitteln und mit `--item 'SERVICE/PFAD'` angeben.
   `--panel` wählt bei Bedarf die verifizierte Busverbindung von plasmashell.
   Der Beobachter bindet sich für den Lauf an beide eindeutigen Busnamen.
   Nach einem Neustart von Panel oder Organizer eine neue Messung beginnen.

   ```bash
   gdbus call --session --dest org.kde.StatusNotifierWatcher --object-path /StatusNotifierWatcher \
     --method org.freedesktop.DBus.Properties.Get org.kde.StatusNotifierWatcher RegisteredStatusNotifierItems
   ```

4. Nach `sni.ready` zunächst den neutralen Panel-Ausschnitt aufnehmen. Ein
   tatsächlich gekoppeltes KDE-Connect-Gerät verbinden. Auf die passende
   `sni.getall.reply` mit `kde=connected` warten und denselben Ausschnitt
   erneut aufnehmen. Danach trennen, die Antwort und den neutralen
   Ausschnitt erfassen. Weitere Tray-Aktivitäten und die Symbol-Testvorschau
   für diesen Vergleich ruhen lassen. Frühe und spätere Bilder getrennt
   kennzeichnen. Ein gültiger Buslauf allein belegt keine sichtbare Farbe.
5. Den Beobachter auslaufen lassen oder mit Strg+C beenden. Offene
   Seriennummern in `sni.stop.pending` kennzeichnen unvollständige Paare.
   Den Organizer regulär beenden, damit die GTK-Aufzeichnung endet.

## Lesen der beiden Spuren

Chronologische Ausgabe mit Python aus demselben Terminal:

```bash
python3 - "$messordner/gtk.jsonl" "$messordner/bus.jsonl" <<'PY'
import json
import sys
rows = []
for name in sys.argv[1:]:
    with open(name) as source:
        rows.extend(json.loads(line) for line in source)
for row in sorted(rows, key=lambda r: r["mono_ns"]):
    print(json.dumps(row, ensure_ascii=False))
PY
```

| Messpunkt | Was sich ablesen lässt |
| --- | --- |
| `gtk.idle.queued/begin/end` | Anlass und lokale `id` verbinden Einreihung mit Ausführung. `queue_ms` misst die Wartezeit, `elapsed_ms` die Callbackdauer. |
| `gtk.heartbeat` | Abstand zweier GLib-Callbacks (`gap_ms`) und Verspätung gegenüber 250 ms (`late_ms`). `mono_ns` bezeichnet das Ende dieses Abstands. |
| `tray.phone.report`, `tray.kde.connection`, `tray.phone.sync_activity` | Beginn und Ende der Dienstabfragen beim Aktualisieren des Symbols. `phone.status.*` und `tray.phone.menu` erfassen zusätzliche Dienst- und Menüabfragen bei der Telefon-Statusmeldung. |
| `tray.icon.selected/cached`, `tray.icon.svg`, `appindicator.set_icon_full` | Gewählter Verbindungszustand oder Cachetreffer, gegebenenfalls Erzeugung der SVG-Datei, Übergabe an den Indikator. `preview=true` kennzeichnet die Testvorschau. |
| `sni.new_icon`, `sni.getall.call/reply/error` | Signal des Organizer-Items und Plasmas tatsächliches Aufruf-/Antwortpaar. Derselbe Wert von `serial` bindet die Antwort an den Aufruf. `elapsed_ms` misst nur dieses Paar. |

Für beide Übergänge die Zeitspanne von `call` bis zur passenden `reply`
mit den GTK-Zeiten vergleichen. Ein langer Dienstaufruf auf der Thread-ID
(`tid`) des Herzschlags und eine überlappende GTK-Lücke grenzen den
betroffenen Code ein. Bei regelmäßigen Herzschlägen während einer späten
Antwort bleiben andere Abschnitte der Übergabe zu untersuchen. Ein
zeitlicher Überlapp allein weist keine Ursache nach. `ok` am Ende eines
Messabschnitts bedeutet, dass der umschlossene Code zurückgekehrt ist.
Ein intern behandelter Dienstfehler kann dabei einen Ersatzwert liefern.

Die beiden Prozesse vergeben lokale Kennungen für verschiedene Zwecke.
Der Abgleich über die Prozessgrenze verwendet Zeit, Signalfolge und den
aus `IconName` gelesenen Zustand. `neutral` steht für das normale Buch,
`inactive` für eine andere bekannte Variante ohne KDE-Markierung und
`unknown` für eine fehlende oder unbekannte Symbolangabe. Gerätedaten,
Dienstnutzlasten und vollständige Symbolpfade gehören nicht zur Messspur.
