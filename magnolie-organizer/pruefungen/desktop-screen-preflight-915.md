# Desktop-Vorprüfung für ScreenCast (#915)

## Anlass und Umfang

[Issue #915](https://github.com/maik3531/Magnolie-Organizer/issues/915)
beschreibt eine Cinnamon/X11-Sitzung, deren Desktop-Portal Screenshot, aber
kein ScreenCast anbietet. Auf der öffentlichen Ausgangsbasis
`5e26fde491e6b5efdcd1f961379e42376b857628` war bereits eine passive
Provider-Abfrage vorhanden. Ein erreichbarer Diagnoseaufruf und unterscheidbare
Fehlergründe fehlten. Die im Issue dokumentierte private Sender-UI und
Daemon-Anbindung gehören nicht zu dieser Standardbasis.

Der neue Aufruf prüft die angebotenen Portalquellen der aufrufenden Sitzung.
Er diagnostiziert die Voraussetzung für Monitor-/Fensterspiegelung. Er
bescheinigt weder eine funktionsfähige Übertragung noch eine Freigabe des
Senders, eines Paketpaars oder eines zusätzlichen Monitors.

## Aufruf

Aus dem geänderten Quellbaum, im Terminal der zu prüfenden Desktopsitzung:

```bash
/usr/bin/python3 -B magnolie-organizer/bin/magnolie-organizer --desktop-screen-preflight
/usr/bin/python3 -B magnolie-organizer/bin/magnolie-organizer --desktop-screen-preflight --mode window --json
```

Nach Übernahme des Patches in ein installiertes Paket:

```bash
magnolie-organizer --desktop-screen-preflight
magnolie-organizer --desktop-screen-preflight --mode window --json
```

Ohne `--mode` wird `monitor` geprüft. Monitor und Fenster sind getrennte
Quellen; ein Portal kann ausschließlich eine davon anbieten. `--help`
funktioniert auch ohne Gio oder grafische Sitzung. Unbekannte Argumente und
Kombinationen mit anderen Produktmodi werden abgewiesen.

## Verhalten

- Der Launcher verzweigt vor Grafik-, Profil-, Crashreport-, GTK- und
  Telefoninitialisierung. Der Aufruf erzeugt keine Profil- oder
  Bytecode-Dateien.
- Verwendet wird ausschließlich die explizite lokale Unix-Adresse in
  `DBUS_SESSION_BUS_ADDRESS`. Ohne Adresse wird kein Bus gesucht oder
  gestartet. Fremde Socket-Dateien und Systembuspfade werden abgewiesen;
  nach dem Verbindungsaufbau wird die tatsächliche Unix-Peer-UID geprüft.
- Der Verbindungsaufbau hat eine Frist von zwei Sekunden. Danach folgen
  höchstens fünf lesende D-Bus-Abfragen mit je 350 ms Frist und
  `NO_AUTO_START`. Es gibt keinen Wiederholungszyklus.
- Die Abfrage bindet sich an den eindeutigen Owner von
  `org.freedesktop.portal.Desktop` und kontrolliert ihn abschließend erneut.
  Wechsel, Verlust und Abbruch verwerfen positive Ergebnisse.
- `version` und `AvailableSourceTypes` müssen den D-Bus-Typ `u` besitzen.
  Fehlerhafte oder fehlende Properties werden als unklare Prüfung gemeldet.
  Bei `InvalidArgs`/`UnknownMethod` kann eine zusätzliche Introspektion die
  fehlende ScreenCast-Schnittstelle belegen; Fehlertexte werden nicht geraten.
- Die bestehende Provider-API bleibt erhalten. Ihre separat gelesenen
  RemoteDesktop-Geräte begründen weder ScreenCast-Unterstützung noch ein
  Eingaberecht und werden nicht im CLI-Bericht ausgegeben.
- Der aktuelle Magnolie-Sender verlangt Version 3 wegen der Prüfung von
  `source_type`. Version 1/2 wird deshalb trotz angekündigter Quelle nicht als
  nutzbarer Modus gemeldet. Neuere Versionen werden nicht pauschal gesperrt.
- Desktopname und X11/Wayland entscheiden nicht über Unterstützung.
  Screenshot ersetzt ScreenCast nicht. `VIRTUAL` ist nur eine Ankündigung und
  gilt weder als Monitor-/Fensterspiegelung noch als KWin-Abnahme.
- Die Vorprüfung ruft weder `CreateSession`, `SelectSources`, `Start`,
  `OpenPipeWireRemote` noch `Screenshot` auf. Sie ändert keine Einstellungen,
  startet keine Aufnahme und aktiviert keine bisher ungebundene Senderfunktion.

## Auswertung

| Rückgabewert | Bedeutung |
| --- | --- |
| `0` | Das aktuelle Portal bietet den gewählten Spiegelmodus ab Version 3 an. |
| `1` | Sitzungsbus/Portal/ScreenCast fehlen derzeit, die Version reicht nicht oder die gewählte Quelle fehlt. |
| `2` | Die Prüfung ist unklar, fehlgeschlagen oder abgebrochen; auch ungültige Argumente fallen darunter. |

Die JSON-Ausgabe verwendet `schema: magnolie-desktop-screen-preflight-v1`,
`read_only: true`, `scope: portal-only` und `capture_tested: false`.
`status` liefert den maschinenlesbaren Grund, `message` und `hint` erklären
das Ergebnis. `provider.mirror_sources` enthält die bekannten Bits
Monitor = 1 und Fenster = 2; `screen_version` und
`virtual_source_advertised` beschreiben die gemeldeten Fähigkeiten.
Busadressen und lokale Dateipfade werden nicht ausgegeben.

Die Statuswerte sind `available`, `no_session_bus`, `portal_not_running`,
`screencast_missing`, `version_unsupported`, `source_unavailable`,
`probe_timeout`, `probe_denied`, `probe_failed`, `invalid_properties`,
`owner_changed`, `cancelled`, `runtime_unavailable` und `invalid_arguments`.
Ein nicht laufendes Portal wird nicht als fehlende Installation bezeichnet.
Ein Timeout ist kein Nachweis fehlender ScreenCast-Unterstützung.

## Nachweise und Grenzen

Die lokalen Läufe am 11. Dezember 2026 bestanden mit **20 Portaltests**
(einschließlich der sechs bestehenden Fälle) und **sieben echten
CLI-Subprozessfällen**. Der Gegenlauf des fehlenden-Bus-CLI-Tests auf der
Ausgangsbasis scheiterte an einer unerwartet erzeugten Crash-/Profildatei;
derselbe Test besteht mit dem frühen Diagnoseabzweig.

Die vier Paketdateilisten für DEB, RPM, AppImage und Flatpak enthalten das
neue Modul und entsprechen der bisherigen Standardkomposition. Dies ist
eine Quell-/Payload-Prüfung, kein Paketbau und keine Installation.

Zehn zusätzliche Fälle exportieren eigene Portal-Fixtures über echtes Gio
auf einem eigenen D-Bus: Screenshot-only, nicht laufendes Portal ohne
Aktivierung, getrennte Quellen, virtuelle Quelle, alte Version, ungültige
Property, Timeout, Zugriffsverweigerung und geänderte Fähigkeiten. Lokal
wurden diese Fälle wegen einer Sperre bereits beim Erzeugen eines
Unix-Sockets ausdrücklich übersprungen. Der gezielte Workflow
`Desktop ScreenCast preflight` verlangt ihre Ausführung; übersprungene
Fälle lassen den CI-Gate fehlschlagen.

Anschließend bestand [CI-Lauf 48869269472](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48869269472)
mit **37 Tests, null Fehlern und null Skips**. Geprüft wurde der Quellenstand
`2731cd224d30d2b500bfed80e083be99498e30e4` im PR-Mergestand
`77e84169be702c70d149297061154dba521de625` gegen `b3433b56`.
Der echte D-Bus führte damit alle zehn zusätzlichen Fixture-Fälle aus,
einschließlich Screenshot-only, Quellenwahl und Timeout. Derselbe CI-Lauf
bestätigte die Vollständigkeit aller vier Linux-Payloadlisten. Diese
Ergebnisse sind mit [PR #1008](https://github.com/maik3531/Magnolie-Organizer/pull/1008)
verknüpft; der folgende Nachtrag ändert ausschließlich Dokumentation.

```bash
/usr/bin/python3 -B magnolie-organizer/pruefungen/test_desktop_screen_portal.py -v
/usr/bin/python3 -B magnolie-organizer/pruefungen/test_desktop_screen_preflight.py -v
```

Eine tatsächlich angemeldete Cinnamon-/KDE-/GNOME-Sitzung, echte Portalwahl,
sichtbares Bild in Notes, STOP/Drain und KWin-Zusatzmonitor bleiben die
separaten nativen Abnahmekriterien von #915. Dieser Linux-Portalpatch ist
kein Windows-, macOS- oder Android-Abnahmenachweis.

## Primärquellen

- [XDG ScreenCast API](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html)
- [XDG Screenshot API](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Screenshot.html)
- [D-Bus Properties und Owner](https://dbus.freedesktop.org/doc/dbus-specification.html)
- [Gio Unix-Socket-Credentials](https://docs.gtk.org/gio/method.Socket.get_credentials.html)
- [GLib: GetAll bei fehlender Schnittstelle](https://github.com/GNOME/glib/blob/94f25ac1b85604158c05e9126b45819bfc7a20a2/gio/gdbusconnection.c)
