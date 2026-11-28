# #395 – Dauerprüfung: Messwerkzeug vorbereitet, nativer Start blockiert

Stand: 28. November 2026. Nutzerauftrag: den Dauerlauf durch einen separaten
ChatGPT-Testagenten ausführen und belegte Ergebnisse direkt in bestehendem
[Issue #395](https://github.com/maik3531/Magnolie-Organizer/issues/395) hinterlegen.

## Tatsächlicher Status

**Kein nativer Produktpilot und kein 30-Tage-Lauf gestartet.**
Native Produktlaufzeit: **0 Sekunden**, Ressourcenmesspunkte des Organizers:
**0**. Aus dieser Vorbereitung folgt keine Aussage über einen Speicherfehler,
flüssige Bedienung oder die Monatsstabilität des Organizers.

Die Ausführungsumgebung verweigert bereits das Erzeugen eines Unix-Sockets:

```sh
/usr/bin/python3 -c 'import socket; socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)'
```

```text
PermissionError: [Errno 1] Operation not permitted
```

Auch der private D-Bus-Start scheiterte vor der WebView-Erzeugung mit
`Failed to open socket: Operation not permitted`. Die benötigten Bibliotheken
konnten aus offiziellen, signaturgeprüften Debian-Paketquellen rootlos
bereitgestellt und importiert werden. Der verbleibende Blocker ist die
verweigerte lokale IPC, nicht ein fehlender GTK-/WebKit-Import. Der native
Startweg wurde danach nicht weiter versucht. Kein Hintergrund-Dauertest und
keine Ergebnisautomation wurden gestartet.

Der genaue Befund, tatsächliche Importversionen und Cleanup stehen unter
[native-runtime/runtime-blocker.md](native-runtime/runtime-blocker.md) und
[native-runtime/setup-summary.json](native-runtime/setup-summary.json).
Die 31 heruntergeladenen Pakete sind mit Versionen und SHA-256 im
[Paketmanifest](native-runtime/package-manifest.json) dokumentiert;
Paketarchive und Laufzeitbibliotheken werden hier nicht mitgeliefert.

## Bereitgestellter Einzelpatch

[issue395-tray-streaming.patch](issue395-tray-streaming.patch) ändert
ausschließlich die Prüfinfrastruktur:

- `magnolie-organizer/pruefungen/mcp_native_probe.py`
- `magnolie-organizer/pruefungen/test_tray_soak_evidence.py` (neu)

Basis: `71f526dcbaafd43bb9752f820bc8f2dcf83a44bd`.

Die bestehende Kurzlaufgrenze von 30 bis 1.800 Sekunden bleibt erhalten.
Ein längerer Lauf bis 2.592.000 Sekunden benötigt ein ausdrückliches Opt-in
und eine frische absolute JSONL-Datei. Der Prüfer hängt keine ältere Laufzeit
an. Die Messdaten werden fortlaufend geschrieben; im Arbeitsspeicher bleiben
nur feste Phasenaggregate mit ersten/letzten Werten, Spitzenwerten und
Reaktionszeitsummen, Minimum und Maximum. Die bisher mit jeder Messung
wachsende Liste entfällt. Es gibt keine erzwungene Speicherbereinigung.

Start und Ende dokumentieren echte monotone Laufzeit, Prozessstartidentität,
Boot-ID und Skriptprüfsumme. Jeder Prozessmesspunkt enthält PID und
Startticks; CPU-Summen sind Momentaufnahmen lebender Prozesse und dürfen bei
gewechselten Prozessidentitäten nicht als einfache Verbrauchsdifferenz
ausgewertet werden. Aufwärmphase und nachfolgende Messungen bleiben getrennt.
Unterbrechungen und Fehler liefern einen Teilnachweis, keinen bestandenen
Dauerlauf. Die vorhandene Profilisolation bleibt erhalten.

**Dieser Patch behebt keinen nachgewiesenen Produkt-Speicherfehler.** Er
bereitet ausschließlich eine nachvollziehbare lange Messung vor. Produkt-main
wurde nicht geändert und kein Paket gebaut oder veröffentlicht.

## Tatsächlich ausgeführte Prüfungen

| Umfang | Ergebnis | Beleg |
|---|---|---|
| Messwerkzeugfunktionen | 14/14 bestanden, 2,507 s | [Protokoll](measurement-tests.txt) |
| Streaming und begrenzte Datenhaltung | 22.000 echte JSONL-Messpunkte innerhalb der Werkzeugprüfung | [Prüfprogramm](test_tray_soak_evidence.py) |
| Einzelpatch vorwärts/rückwärts gegen die Basis | bestanden, angewendete Bytes identisch; Rücklauf stellt Basis exakt wieder her | [Anwendungsnachweis](patch-verification.json) |
| Einmaliger Prozesssupervisor | 10/10 kurze reale Kindprozessprüfungen bestanden, 1,819 s | [Nachweis](supervisor/validation.json), [Log](supervisor/validation.log) |
| Native Bibliotheksimports | bestanden | [Importlog](native-runtime/import-preflight.log) |
| Privater D-Bus-/GUI-Start | blockiert vor WebView/Produktstart | [Startlog](native-runtime/display-preflight.log) |
| Native Dauerprüfung | nicht gestartet | [Strukturierter Status](STATUS.json) |

Die Messwerkzeugtests isolieren Funktionen per AST und verwenden für
Abbruch-/Statusfälle eine kontrollierte Uhr. Sie sind ausdrücklich kein
nativer GTK-Lauf und keine gemessene Monatslaufzeit. Die neuen Tests laufen
am endgültigen Repository-Pfad; `MAGNOLIE_PROBE_SOURCE` erlaubt eine
ausdrückliche andere Quelldatei.

Der optionale [Prozesssupervisor](supervisor/README.md) startet einen
konfigurierten Prozess genau einmal, schreibt getrennte Logs und atomaren
Status, prüft Host/Boot/PID-Identität und meldet Abbruch oder Timeout. Er
startet nach einer Unterbrechung nicht automatisch neu. Seine geprüften
Kindprozesse sind keine Organizer-Prüfung; auch ein Exitcode 0 ist allein
keine Produktabnahme.

## Nächster konkreter Schritt

Benötigt wird ein dauerhaft verfügbarer autorisierter Linux-Testhost, auf dem
normale Unix-IPC, eine private D-Bus-Sitzung und GTK/WebKit tatsächlich
funktionieren. Die Sandboxgrenzen dieser Umgebung wurden nicht umgangen.
Eine 30-tägige Verfügbarkeit einer kurzlebigen Ausführungsumgebung wird nicht
zugesichert. Ohne eine geänderte geeignete Umgebung diesen gleichen
blockierten Start nicht wiederholen.

Auf dem geeigneten Host zuerst den aktuellen Issue-Stand und aktive
Codex-Bearbeitungsvermerke abgleichen. Diesen quellengebundenen Testpatch
prüfen und einen kurzen nativen Kontrolllauf einschließlich Cleanup
ausführen. Erst nach dessen Erfolg einen einzigen langen Lauf mit neuem
Ergebnisverzeichnis beginnen. Den geprüften Quellstand für die gesamte
Messung festhalten; nach einem Neustart keine getrennten Laufzeiten addieren
und als ununterbrochene Laufzeit ausgeben.

Beispiel für die eigentliche lange Probe auf einem dafür eingerichteten
nativen Host (hier **nicht ausgeführt**):

```sh
mkdir -p /tmp/opencode
env MAGNOLIE_MCP_PROBE_TRAY_SOAK_LONG_RUN=1 \
    MAGNOLIE_MCP_PROBE_TRAY_SOAK_SECONDS=2592000 \
    MAGNOLIE_MCP_PROBE_TRAY_SOAK_WARMUP_SECONDS=1800 \
    MAGNOLIE_MCP_PROBE_TRAY_SOAK_IDLE_SECONDS=300 \
    MAGNOLIE_MCP_PROBE_TRAY_SOAK_JSONL="$PWD/issue395-frischer-lauf.jsonl" \
    xvfb-run -a -s '-screen 0 2560x1440x24' \
    dbus-run-session -- /usr/bin/python3 -B \
    magnolie-organizer/pruefungen/mcp_native_probe.py
```

Der geprüfte Quellpatch behält den bisherigen kleinen isolierten
GTK-/Tray-Umfang: native Anzeige und Tray-Menüpfade, synthetische Navigation,
Fenstergrößenwechsel sowie Prozessbaum-Ressourcen. Telefon-/Baumtransporte
und Erinnerungen bleiben in dieser vorhandenen Fixture ausgeschlossen;
Großbestände, echtes Suspend/Resume, physische Monitor-/DPI-Wechsel, Windows,
installierte Pakete und N100 sind damit nicht abgenommen. Auch ein später
erfolgreicher 30-Tage-Lauf dieser Teilprobe darf #395 deshalb nicht als
vollständig erledigt erklären.

## Koordination und Fortsetzung

Dieser Vorbereitungsumfang ist abgeschlossen; der native Dauerlauf ist
blockiert und **nicht aktiv reserviert**. Keine neue Fehlersuche, keine neuen
Issues und kein konkurrierender Produktfix werden daraus abgeleitet. Eine
spätere tatsächliche Messung erhält ihren Start-/Endvermerk und die
quellengebundenen Ergebnisse direkt in #395. Die übrigen bestehenden
Patcharbeiten und die vom Nutzer festgelegte Abschluss-/Pausenregel bleiben
unverändert.
