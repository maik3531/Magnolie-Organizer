# Tray-Dauertest zu #395

## Umfang und Stand

Der vorhandene `mcp_native_probe.py` prüft die Linux-Produktquelle mit echtem
GTK/WebKit, registriertem AppIndicator und den tatsächlichen Gtk-Menüpfaden
zum Verbergen und Wiederherstellen. Dieser Folgepatch verbindet den bestehenden
Langmodus mit dem vorhandenen Großbestands-Generator und erweitert die Belege.

`MAGNOLIE_MCP_PROBE_LARGE_BOOK_ROWS=10000` erzeugt 50.000 Einträge,
`50000` erzeugt 250.000 Einträge: jeweils gleich viele Termine, Aufgaben,
Kontakte, Notizen und Jahrestage. Ohne diese Variable bleibt das kleine Testbuch.
Die generierten Terminserien, Bestandszahlen und genaue Eingabeprüfsumme werden
mitgeschrieben. Es werden ausschließlich isolierte synthetische Profile erzeugt.

Die 250.000er-GTK-Vollfolge und der frühere kleine 30,554-s-Tray-Pilot sind in
[#395](https://github.com/maik3531/Magnolie-Organizer/issues/395) dokumentiert.
Sie ersetzen keinen nativen Pilotlauf **dieses** kombinierten Folgepatchs.
57 Werkzeugprüfungen und eine zusätzliche 250.000er-Node-Prüfung der
Inhaltsfingerprints bestehen. Der kombinierte native Pilot ist noch offen:
In der Entwicklungsumgebung wird bereits `socket(AF_UNIX, SOCK_STREAM)` mit
`EPERM` abgewiesen; WebKit2 und Xvfb fehlen ebenfalls. Dort keinen Langlauf
starten und keine Schutzmaßnahmen abschalten.

## Was gemessen und geprüft wird

- Vorbereitungszeit, aktive Messdauer und abschließende Verifikation getrennt.
  Vor dem aktiven Start müssen alle fünf Bestandszahlen im Renderer stimmen
  und der normale Speichervorgang erfolgreich bestätigt sein (SaveACK).
- Kalender, Jahrestage, Notizen, Adressen, Aufgaben und Planer sowie drei
  Fenstergrößen werden wiederholt durchlaufen. Die Antwortzeit beschreibt
  synthetische Registerwahl beziehungsweise bestätigte GTK-Sichtbarkeit;
  sie ist keine Messung der vollständigen Zeichnung oder physischen Eingabe.
- Während verborgener Phasen werden native Sichtbarkeit und der eigene
  Prozessbaum regelmäßig geprüft. Es gibt dabei keine JavaScript-Abfragen,
  die die verborgene Seite künstlich aufwecken. RSS, PSS, CPU-Zähler,
  Prozessidentität, Threads und Dateideskriptoren stehen in den Rohdaten.
- Quellmanifest vor dem Laden und nach dem Test, Fingerprint der erzeugten
  Eingabe, bestätigter Dateistand und vollständiger Rendererinhalt werden
  gebunden. Die Inhaltsprüfung überträgt höchstens 256 Arrayeinträge pro
  Abschnitt, jeweils höchstens 1 MiB JSON. Sie exportiert kein vollständiges
  250.000er-Buch in den Python-Prozess. Einzelne übergroße Metadatenfelder
  führen zu einem sichtbaren Prüfungsfehler.
- Rendererabbrüche werden über das offizielle
  [WebKit-Signal](https://webkitgtk.org/reference/webkit2gtk/stable/signal.WebView.web-process-terminated.html)
  erkannt. Vor dem absichtlichen Beenden bei der Bereinigung wird der Beobachter
  entfernt. Es gibt keinen automatischen Neustart, keine Cache-Leerung und
  keine erzwungene Garbage Collection.
- Der Abschlussbeleg folgt erst nach der Beendigung des Prüfthreads und der
  bisherigen privaten Dienst-/Profilbereinigung. Die Messdatei muss dabei
  noch dieselbe unveränderte Datei sein. Ein abgebrochener Lauf bleibt ein
  Teilnachweis und wird nicht mit einem neuen Lauf addiert.

Die Datenprüfung erfolgt an ruhenden, bestätigten Buchgrenzen. Die abschnittsweise
Rendererprüfung ist keine atomare Momentaufnahme bei gleichzeitigen Änderungen.
Aktive Telefon-/Baumtransporte, Erinnerungen, echte Suspend-/Resume-Ereignisse,
physische Tray-Klicks, Monitor-/DPI-Wechsel, Windows, N100 und installierte
Pakete sind weiterhin separate Abnahmen. Die bestehende isolierte Probe hält
ihre nicht geprüften Transportdienste inaktiv. `full_issue_395_acceptance`
bleibt deshalb immer `false`, auch nach einem vollständigen 30-Tage-Lauf.

## Parameter

| Variable `MAGNOLIE_MCP_PROBE_TRAY_SOAK_…` | Bedeutung |
| --- | --- |
| `SECONDS` | 0 deaktiviert; regulär 30–1800 Sekunden |
| `LONG_RUN=1` | Erlaubt ausdrücklich bis 2.592.000 aktive Sekunden; verlangt einen absoluten frischen `JSONL`-Pfad |
| `JSONL` | Fortlaufende Messdatei; bestehende Dateien und Links werden nicht überschrieben |
| `WARMUP_SECONDS` | Nichtnegative Aufwärmphase innerhalb der aktiven Dauer; Standard maximal 60 Sekunden |
| `IDLE_SECONDS` | Verborgene Phase pro Zyklus, 1–3600 Sekunden; Standard 15, im Langmodus 300 |
| `SAMPLE_SECONDS` | Abstand der Messpunkte in der verborgenen Phase, 1 bis `IDLE_SECONDS`; Standard höchstens 60 |

Großbestands-Teilmodi `STARTUP_ONLY`, `SAVE_ONLY`, `ANNIVERSARIES_ONLY`,
`SAVE_TRACE` und `PHASE_TRACE` dürfen nicht zugleich mit dem Tray-Test laufen.
Die gesamte Prozessfrist beträgt die aktive Zieldauer plus 600 Sekunden;
Vorbereitung und Abschlussverifikation haben jeweils eigene 240-Sekunden-Grenzen.
Ein begonnener letzter Zyklus wird mit mindestens einer Sekunde verborgener
Phase abgeschlossen. Die tatsächliche Dauer wird gemessen, nicht aus der
angeforderten Zahl übernommen. Verkürzte letzte Leerlaufphasen werden in der
Auswertung von vollständigen Leerlaufphasen getrennt.

## Native Durchführung

Auf einem dauerhaft verfügbaren isolierten Linux-Prüfhost den vorhandenen
GTK-/WebKit-/AppIndicator-Prüfablauf und dieselben Ressourcenbegrenzungen
verwenden. Genau einen größeren Lauf gleichzeitig starten. Den geprüften
Quellstand während des gesamten Laufs unverändert lassen; der neue Quellhash
erfasst auch die Prüfskripte. Den bisherigen Prozesssupervisor aus dem
[#395-Handoff](https://github.com/maik3531/Magnolie-Organizer/issues/395#issuecomment-7245399354)
bei Verwendung auf die neue Frist abstimmen, ohne automatische Wiederanläufe.

Zuerst ein kleiner Pilot, danach ein Pilot mit dem beabsichtigten Großbestand.
Beispiel aus der Repositorywurzel, mit bereits vorhandenen nativen Abhängigkeiten:

```sh
mkdir -p /tmp/opencode
mkdir -p "$PWD/tray-results"
env MAGNOLIE_MCP_PROBE_LARGE_BOOK_ROWS=50000 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_SECONDS=600 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_JSONL="$PWD/tray-results/250k-pilot.jsonl" \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_WARMUP_SECONDS=60 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_IDLE_SECONDS=60 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_SAMPLE_SECONDS=15 \
  xvfb-run -a -s '-screen 0 2560x1440x24 -nolisten tcp' \
  dbus-run-session -- /usr/bin/python3 -B \
  magnolie-organizer/pruefungen/mcp_native_probe.py

python3 -B magnolie-organizer/pruefungen/tray_soak_report.py \
  "$PWD/tray-results/250k-pilot.jsonl" > "$PWD/tray-results/250k-pilot-report.json"
```

Für den kleinen Pilot `LARGE_BOOK_ROWS` weglassen. Nach bestandenen nativen
Piloten auf einem unverändert laufenden Host den **frischen** Monatslauf mit
folgenden Parametern im selben kontrollierten Ablauf starten:

```sh
env MAGNOLIE_MCP_PROBE_LARGE_BOOK_ROWS=50000 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_SECONDS=2592000 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_LONG_RUN=1 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_JSONL="$PWD/tray-results/250k-30days.jsonl" \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_WARMUP_SECONDS=3600 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_IDLE_SECONDS=300 \
  MAGNOLIE_MCP_PROBE_TRAY_SOAK_SAMPLE_SECONDS=60 \
  xvfb-run -a -s '-screen 0 2560x1440x24 -nolisten tcp' \
  dbus-run-session -- /usr/bin/python3 -B \
  magnolie-organizer/pruefungen/mcp_native_probe.py
```

Die Befehle sind eine Startanleitung, kein Nachweis ihrer nativen Durchführung.
Die Prüfumgebung dieses Patches kann die dafür nötige Unix-IPC nicht bereitstellen.
Weder ein Chat noch ein kurzlebiger Ausführungscontainer garantieren einen
ununterbrochenen Monat. Bei Unterbrechung die vorhandene Datei aufbewahren;
einen neuen Lauf unter neuem Namen getrennt beurteilen.

## Auswertung und Rückgabewerte

`tray_soak_report.py` liest genau eine JSONL-Datei in einem Durchgang. Im Speicher
bleiben feste Phasenaggregate und der vorherige Prozessmesspunkt. Es prüft die
Folge `start → ready → sample… → result → cleanup`, Prozessidentität, Zeiten,
Hide/Idle/Restore-Paare und tatsächliche Vorher-/Nachher-Fingerprints.

- **0:** Der aufgezeichnete Teilumfang wurde vollständig abgeschlossen.
- **1:** Unvollständiger oder fehlgeschlagener Teilumfang, etwa laufende Datei,
  Abbruch, fehlender Bereinigungsbeleg, Datenänderung oder zu kurze Laufzeit.
- **2:** Ungültiger Nachweis, etwa abgeschnittene JSON-Zeile, doppelte Schlüssel,
  rückläufige Zeit, ersetzter Prüfprozess oder zusammengehängte Läufe.

Nach der Aufwärmphase werden erste/letzte/Spitzenwerte und eine beschreibende
RSS-Steigung getrennt nach vergleichbaren verborgenen Phasen ausgegeben.
Große Messlücken bleiben sichtbar. CPU-Differenzen werden nur für identische
PID-/Starttick-Paare gebildet; ein Prozesswechsel macht das Intervall unvollständig.
Eine steigende oder flache RSS-Kurve allein ist keine Leckdiagnose oder
Stabilitätsfreigabe. In den Rohdaten bleiben PSS, Threads und Deskriptoren für
die weitere Ursachenprüfung erhalten.

## Werkzeugregressionen

Aus `magnolie-organizer/pruefungen`:

```sh
python3 -B -m unittest -v test_tray_soak_evidence.py \
  test_tray_soak_support.py test_tray_soak_report.py
```

Die Steuerfälle verwenden kontrollierte GTK-Adapter und eine simulierte Uhr.
Die Fingerprintfälle führen das tatsächlich erzeugte JavaScript in Node aus.
Node muss für diese Prüfungen vorhanden sein. Die 22.000-Punkte-Prüfungen testen
begrenzten Messwerkzeug-/Auswertungsspeicher, keine verstrichene Monatsdauer.
