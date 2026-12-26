# Windows: integrierte Status-Retry-Regressionen (#275)

## Umfang und Quellbasis

Nutzerauftrag vom 09.12.2026: den vorhandenen Status-Retry mit integrierten
Regressionstests absichern. Ausgangsbasis ist `main` bei
`70a604472e15420cc06be216391fb8e9c52ca368`.

Der [kumulative Patch vom 08.12.2026](https://github.com/maik3531/Magnolie-Organizer/blob/0913c2617f01c3948e266e98173d19e57c6a2a7a/patches/open-issue-review-2026-12-05/275-runtime-retry.patch)
war dort noch als separates Artefakt hinterlegt. Seine beiden Änderungen
werden unverändert in `magnolie-organizer-windows/app/web/anwendung.js`
übernommen. Vorwärtsanwendung und umgekehrte Anwendbarkeitsprüfung mit
`git apply` bestanden. Der ältere reine Pending-Patch vom 05.12. wird
dadurch ersetzt.

Bei der GitHub-Übergabe wurde der inzwischen ergänzte `main`-Stand
`63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e` mit den Nachweisen zu #75
übernommen. Der einzige Zusammenführungskonflikt betraf die beiden neuen
Abschnitte in `ARBEITSSTAND.md`; beide bleiben vollständig erhalten.
Produktquellen und Testdateien sind gegenüber dem geprüften Stand bytegleich.

Die neuen Fälle stehen im bestehenden
[`mcp-internet-accounts.js`](../magnolie-organizer-windows/tests/mcp-internet-accounts.js).
Jeder Fall startet über den vorhandenen `desktop-state-regressions.js`-Harness
die vollständige Windows-Weboberfläche mit eigenen synthetischen Kontakten,
Notizen und Konten. Anmeldung und Entfernung beginnen durch echte DOM-Buttons
beziehungsweise den Bestätigungsdialog. Die tatsächlichen App-Callbacks und
Renderer laufen unverändert; native Antworten und Timerzustellung werden
kontrolliert. Der gemeinsame Harness bleibt unverändert.

## Die 17 neuen Fälle

| Gruppe | Fälle | Geprüftes Verhalten |
| --- | ---: | --- |
| Leerlauffehler | 1 | Konten und Fehler bleiben sichtbar; kein automatischer Auftrag. |
| Bestätigte Google-/Microsoft-Aktion | 2 | Vier Statusfehler nacheinander erhalten die Sperre; Erholung setzt das normale Polling fort. |
| Angenommene Anmeldung | 3 | Google, Outlook.com und Microsoft 365; eine Statusantwort vor dem Start-ACK löst die Sperre nicht. Fehler vor dem ersten Providerstatus starten keine zweite Anmeldung. |
| Runtime-Vorbereitung | 3 | Einstieg über Status, Anmeldung und Entfernung; Fehler sichtbar, anschließend wieder normaler Fortschritt. Der Entfernen-Auftrag wird nicht wiederholt. |
| Kontoaktion mit Runtime-Zwischenantwort | 2 | Fortbestehende sichtbare Sperre bei Runtime-Fortschritt und Statusfehlern, anschließend regulärer Abschluss. |
| Terminaler Providerfehler | 2 | Google-/Microsoft-Fehler beendet die Abfragephase und bleibt sichtbar. |
| Native Deaktivierung | 1 | `{bereit:false}` ohne Fehler-/Runtimefeld beendet das Warten. |
| Lesefehler nach Abschluss | 1 | Eine beendete Aktion erzeugt keinen neuen Retry und kein weiteres `eds_status`. |
| Explizite Ablehnung | 2 | Anmelde-/Verwaltungsablehnung bleibt terminal und zeigt ihre Meldung. |

Die nativen Antwortformen sind mit `BridgeDispatcher.Sync.cs` abgeglichen:
Statuslesefehler liefern `{bereit:false,fehler:...}`, Runtime-Fortschritt
`{bereit:false,runtime_updating:true}` und die entsprechenden Aktionscallbacks
`{ok:false,runtime_updating:true}`. Ein fehlgeschlagenes Statuslesen enthält
keinen autoritativen Abschluss der zuvor angenommenen Aktion.

Die Fälle prüfen genau einen noch ausstehenden Timer: 10 Sekunden nach
Lesefehlern, 3 Sekunden bei gesundem Fortschritt. Ein ausgelieferter Timer
sendet ausschließlich `internet_konten_status`. Erst ein bestätigter Abschluss
fordert einmal `eds_status` an und entfernt den Timer. Abgebrochene und bereits
ausgelieferte Timer werden getrennt gezählt; die Starttimer der Anwendung
liegen außerhalb der Messgrenze.

Zusätzlich werden alle ausgehenden Nachrichten einschließlich verzögerter
Zusatzarbeit verglichen. Lokale Daten, Einstellungen, Speicherauftragszahl,
bestehende Konten und ungespeicherte Briefkasten-URL/Kennwort bleiben erhalten.
Die Entwürfe werden aus dem aktuellen DOM gelesen. Ein Standardlauf ohne
Windows-Webquellen oder ohne irgendeine Webquelle scheitert ausdrücklich.

## Ausgeführte Prüfungen

Linux-Host, Node `v24.22.3`, jsdom `26.1.0`. Die Zeitzonenressourcen wurden
vorher mit dem bestehenden `zeitzonen_erzeugen.py` aus den gebundenen
`port-adapters/timezones`-Eingaben erzeugt. Alle drei Varianten verwenden
dieselben neuen Testbytes und vollständige Webquellen.

| Produktstand | Neue Fälle | Prozessstatus |
| --- | ---: | ---: |
| Unverändertes `main` bei `70a6044` | 4/17 bestanden; 13 erwartete Regressionen | 1 |
| Nur älterer Pending-Patch aus `70debad7` | 11/17 bestanden; 6 Runtime-Regressionen | 1 |
| Kumulativer Patch mit integrierten Tests | 17/17 bestanden | 0 |

Die bestehenden MCP-Kontoprüfungen bestehen weiterhin für Windows und Linux.
Der abschließende gemeinsame Lauf dauerte 3,33 Sekunden bei unverändertem
15-Sekunden-Watchdog. Der gleiche Test besteht im eigenständigen Verzeichnislayout
`Magnolie-Organizer-Windows-2.0.34/app/web` mit eingebetteter Linux-Quelle unter
`shared/magnolie-organizer/web`: erneut 17/17 sowie beide bisherigen MCP-Läufe,
Prozessstatus 0. Die beiden absichtlich unvollständigen Quelllayouts scheitern
jeweils mit Prozessstatus 1 an der erwarteten Auswahlprüfung.

Drei benachbarte Testprogramme bestanden nach Anwendung des Produktpatches:

- `account-management-ui.js` – Kontoliste, Entfernen, Abbruch und lokale Daten.
- `mcp-microsoft-signin.js` – Anmeldeablauf, parallele Aktionen, Abbruch und späte Antworten, für beide Weboberflächen.
- `mcp-sync-settings.js` – Einstellungen, Quellen-/Speichergrenzen und Routing, für beide Weboberflächen.

`node --check` und `git diff --check` bestanden. Ein unabhängiger Review
bestätigte den Callback-/Timervertrag; seine beiden Hinweise zur verbindlichen
Windows-Testauswahl und zum versionierten Quellarchivpfad sind berücksichtigt.

SHA-256 der geprüften Quellen:

- `app/web/anwendung.js`: `d885a75bba9320457ffc80fc8a7751d458762a95edf491cec592476ec7967883`
- `tests/mcp-internet-accounts.js`: `2dac3ae2d736fffc53563207a178d9cf330061383a43e625e1dd486ec00f76b0`

## Regulärer Aufruf und CI

`tests/run.js` führt `mcp-internet-accounts.js` bereits als begrenzten Prozess
aus und wertet dessen Exitstatus aus. `package.json` startet diesen Runner
über `bun run test`; `BuildSource.ps1` verwendet ihn im entpackten
Quellarchiv und `Build.ps1` beim anschließenden Bau. Der Windows-Push-Workflow
erfasst die geänderten Pfade. Testregistrierung, Paketmanifest, Lockdatei,
Workflow und Abhängigkeiten benötigen keine Änderung.

Gezielter Aufruf nach der üblichen Ressourcen- und Abhängigkeitsvorbereitung:

```sh
cd magnolie-organizer-windows
node tests/mcp-internet-accounts.js
node tests/account-management-ui.js
node tests/mcp-microsoft-signin.js
node tests/mcp-sync-settings.js
```

## Verbleibender Umfang von #275

Diese Prüfung belegt Frontend, DOM und ausgehende Bridge-Aufträge mit
kontrollierten Antworten. Die Windows-/Bun-CI, native Thunderbird-/Provider-
und OAuth-Störungen sowie Paketinstallation sind getrennte Abnahmen.
Die vollständige Offline-/Auth-/Providerführung, fehlende Antworten und
Abbruch bei Dauerstörung bleiben in #275 offen. Die Tests setzen keine
Konten zurück und führen keine reale Anmeldung aus. #272 bleibt für
Komponenteninstallation und Recovery zuständig.
