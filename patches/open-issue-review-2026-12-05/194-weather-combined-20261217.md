# #194 – Kombinierte Anwendungsprüfung 17.12.2026

Basis main `5e6fe531557cb55a17f80bded568a72ac032f31c`; Lieferbasis `a95ed027f49392dec6dfe5a40cdf708b16d08dbe`. Unabhängige reine Quell-/Kontextprüfung der bereits vorhandenen sechs Patchdateien, keine neue Produktimplementierung. Release v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026) und Notes 1.0.22 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a / 0a3a981a7b9461c09794a171e6f2c204a41f0a6c erneut anhand GitHub-Releases/Tagrefs bestätigt; macOS/Tablet 1.0.1 im Release, bisher Beta, kein neuer Kanal-/Paketnachweis.

## Tatsächlich ausgeführte Reihenfolge
| Patch | Git-Blob | eindeutige vollständige Hunks |
| --- | --- | ---: |
| 194-weather-web-rebase-20261217.patch | 0a650fbde3d5939581c7a86c7adc336ce4bf18be | 12 |
| 194-weather-native-read-deadline-20261215.patch | 82b8fca62b367561d91141340f515d77a8753984 | 2 |
| 194-weather-windows-queue-abort-20261215.patch | cb667f95c7d3899b503ece1da6e3e9e391caf80a | 2 |
| 194-weather-linux-thread-abort-20261216.patch | 69d74346693bd77d1042ace89223729e0736ee42 | 2 |
| 194-weather-mcp-linux-20261216.patch | 0bff4a7314fda0ad12c8eb03a8db23153bc996d0 | 5 |
| 194-mcp-native-deadline-20261216.patch | 5d5f24a7a5f4c725c7e431ea4b48a4add7366af2 | 2 |

25/25: Jede Unified-Diff-Hunk-Kopfzeile auf alte/neue Zeilenzahl geprüft, jeweils den vollständigen Altblock eindeutig im aktuellen kumulierten Quelltext gesucht und durch den neuen Block ersetzt. Alle Positionen und Alt-/Neublöcke protokolliert, danach in umgekehrter Gesamtfolge den jeweiligen Neublöcken exakt den Altblock zurückgegeben. Alle sechs vollständigen Quelltexte nach Rücknahme exakt textgleich; beide neu hinzugefügten Dateien vollständig entfernt. Keine Kollision mit dem vollständigen, nicht abgeschnittenen main-Git-Baum (test_weather_dispatch.py und test_native_mcp_weather.py fehlen dort). Keine der vier alten Wetter-Webpatchdateien zusätzlich angewandt.

## Exakt rückrekonstruierte Quellblobs
- magnolie-organizer/web/anwendung.js: f0199573223d34a7c877dddac44a899d6d7004f1
- magnolie-organizer-windows/app/web/anwendung.js: 324c8b9b3b617d1e067b41da2573f78a02c97075
- magnolie-organizer/bin/magnolie-organizer: 1b4d0f4b55c3c5cb21db42c497041259439a107b
- magnolie-organizer/pruefungen/test_weather_fallback.py: 1f10a32b1d63a02a5e292f3614076bf770cae300
- magnolie-organizer-windows/BridgeDispatcher.cs: 45dac7dd8adce00a9a82edb8cbb2e8d532ec275e
- magnolie-organizer-windows/tests/BackgroundLifecycleTests.cs: 51789f0bbed57a5e628aea063c53e71747b15a2c

**Grenzen:** Textkontextprüfung im Speicher über vollständige GitHub-Dateiinhalte, kein neuer echter Git-Apply, keine Kompilierung, keine neuen Laufzeit-/CI-/Provider-/DOM-/Pakettests. Die bereits gespeicherte Rebase-Matrix (24/76 → 76/76 V8-Hostfälle) rückgelesen, nicht erneut ausgeführt. Dieses Ergebnis bestätigt Anwendbarkeit der zusammengehörigen Textänderungen, nicht die fachliche Vollständigkeit des gesamten MCP-Auftrags. Die Windows-Abbruch-/Adapter-Laufzeit und öffentliche Toolregistrierung bleiben offen. Frühere übrige #194-Diagnosepatches sind nicht Bestandteil dieser Sechserprüfung.

Aktueller offener Bestand per zwei REST-Seiten nach Erstellung: 142 Fachissues, 16 PRs. #128/#691 offen. #1313 inzwischen gemergt (f0ff98268a0a93b70cc330271fb170f78c02206f, 16.12.2026); #1334 neu offen, Head e67edb59a03843f50e5759c6e8e8e975090f96de, zum Abrufzeitpunkt mergeable=true, noch keine unabhängige vollständige PR-Abnahme. Kein neuer Issue-/PR-Eintrag, kein Produkt-main-Merge oder Release.

Nächster freier Produktumfang bleibt #194 Windows-Gegenadapter mit NativeActorBookSource/Freigaben, echter Abbruch und konsistenter 25s/30s/35s-Budgetvertrag; vor Start #194 und fremde Reservierungen erneut prüfen. Weitere #194-Werkzeuge, #258/#272 und neue PRs nach ursprünglicher Erstellung; ältere Reservierungen und Lieferlücken erhalten. Abschluss/Pause nicht erreicht.
