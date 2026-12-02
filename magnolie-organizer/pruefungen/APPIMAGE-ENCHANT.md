# Enchant im Linux-AppImage prüfen (#897)

Auf dem Zielsystem die Wörterbücher benennen, die für den Test installiert sind.
Der folgende Aufruf prüft den privaten 2.0.31-Kandidaten aus #894 mit Deutsch und
US-Englisch. Er benötigt Python ab 3.10, GNU `timeout` und ein ausführbares
temporäres Verzeichnis mit Platz für eine Kopie und den entpackten Paketinhalt.

```sh
python3 magnolie-organizer/pruefungen/appimage_enchant_check.py \
    ./Magnolie-Organizer-2.0.31-x86_64.AppImage \
    --sha256 e587ede050fb54713a6aa89cfbd982161d3fadfaa419b1ae9c2d03e6743429f8 \
    --case de_DE Wörterbuch Wörrtterbuuch \
    --case en_US dictionary dictionarry > enchant-897.json
```

Die Prüfsumme muss zur verwendeten Datei passen. Für ein einzelnes installiertes
Wörterbuch genügt ein `--case`, für weitere regionale Wörterbücher lässt es sich
wiederholen. Jede Sprachprobe braucht ein richtiges Wort und einen Tippfehler.

| JSON-Feld | Was gemessen wird |
| --- | --- |
| `host_enchant` | Gegenprobe auf dem Wirt mit dessen Enchant, angebotenen Wörterbüchern, tatsächlich gewähltem Provider und beiden Wortergebnissen. |
| `appimage_enchant` | Derselbe Aufruf in der Paketlaufzeit. `providers` und `available_dictionaries` sind die Angaben des Brokers. `checks[].selected` stammt vom tatsächlich geöffneten Wörterbuch. `loaded_libraries` zeigt die geladenen Pfade. |
| `organizer` | Pro Sprachtag ein neuer Prozess mit dem Python und dem Programm aus dem Paket. Aufruf von `woerterbuch_laden` und `rechtschreib_pruefen`. Dokumentiert werden Sprachauswahl, Python-Anbindung, Provider, Worturteile, Vorschläge und Fehler. |
| `provider_symbol_errors` / `stderr` | Erkannte Provider-Symbolfehler und vollständige Diagnoseausgabe des jeweiligen Prozesses. |

Das Werkzeug kopiert und hasht das AppImage vor dem Entpacken. In einer separaten
Kopie des entpackten `AppRun` ersetzt es die Auswahl des Python-Einstiegspunkts.
Bibliothekspfade und Laufzeitvorbereitung kommen aus dem geprüften Paket. Jeder
Prüfprozess erhält ein leeres temporäres Benutzerprofil. Auf diese Weise kann
der Organizer sein persönliches Wörterbuch anlegen, ohne das Benutzerprofil des
Testers zu ändern.

Bei getrenntem Pythonlayout lädt der Worker die Implementierung aus
`usr/share/magnolie-organizer/python/` direkt. Der öffentliche Starter würde
ansonsten das Hauptprogramm mit Ersteinrichtung öffnen. Beim älteren Layout
lädt der Worker weiterhin die Implementierung aus `usr/bin/`.

Exitcode 0 verlangt für alle angeforderten Sprachtags einen erfolgreichen
Worttest in beiden Paketpfaden, den passenden Wörterbuchtag, einen identifizierten
Provider und einen Lauf ohne erkannte Provider-Symbolfehler. Ein regionaler
Rückfall ist im Bericht sichtbar. `dictionary_unavailable` bedeutet, dass Enchant
dieses Wörterbuch nicht öffnen konnte. Ein fehlender Python-Baustein und andere
Organizer-Fehler stehen in `checks[].fehler`. Auch wenn `richtig` in diesem Fall
`true` lautet, schlägt die Prüfung fehl. Die Host-Gegenprobe hilft bei der
Einordnung fehlender Wörterbücher und entscheidet nicht über den Paketstatus.

Für die native Abnahme das unveränderte AppImage mit derselben SHA-256 auf
Ubuntu 26.04 in der GNOME-Sitzung starten. In einer Testnotiz die geprüfte
Sprache wählen, die Rechtschreibprüfung einschalten und beide Wörter jeweils
mit einem Leerzeichen abschließen. Sichtbare Unterstreichung und Vorschläge
beim Rechtsklick auf das unmarkierte Wort für beide Wörter protokollieren.
Den JSON-Bericht, das Startprotokoll und die Beobachtung mit Paketprüfsumme und
Desktopsitzung in #897 festhalten.
