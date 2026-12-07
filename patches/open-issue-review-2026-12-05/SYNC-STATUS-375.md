# #375 – bestätigte Synchronisationsanzeige: Zeitzonen-Grenzfälle und Quellparität (07.12.2026)

## Basis und Koordination

- Öffentliches main `e002438e3594f0102c76f7ca9370ab6602b55584`, Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`.
- GitHub-Releases/Assets frisch über API gelesen: v2.0.34 veröffentlicht am 05.12.2026 10:18:36 UTC, kein Draft/Prerelease; Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 Beta-Produktlinien. Notes direkt 1.0.22 aus v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, separater Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. F-Droid-Katalog am 07.12. erneut gelesen: 1.0.21, hinzugefügt 04.11.2026. Store laut #113 öffentlich, exakte signierte MSIX-Bindung nicht belegt; Play nicht erneut bestätigt.
- #375 und beide Kommentare gelesen; letzter Quellzwischenstand 3706e84d, keine neue native Installation/Geräteprüfung freigegeben. #374 und #394 geschlossen, native Abnahme ausdrücklich in #375 konsolidiert. Keine passenden PRs bei der Suche nach "#375", keine offenen PRs bei Beginn. Kein Eingriff in #330-Nachfolge/aktive Medienarbeit.
- Keine neue Implementierung oder konkurrierende Reservierung, nur lesender Quellabgleich mit zusätzlichem Grenztest.

## Neue ausgeführte Prüfung

Jeweils vollständige Linux-/Windows-Webquelldateien an beiden Pins gelesen. Aus ihnen wurden die tatsächlichen Methoden `organizerZeitzone`, `formatGebiet`, `datumText`, `aktualisiereGeraeteSyncStatus` entnommen und in einem V8-Host ausgeführt. Tatsächlicher vollständiger versionierter TZ-Port, Resolver, Datenmodell 2026egtz und Provenienz pro Pin geladen. Ausschließlich DOM-Ziel, Übersetzungsfunktion, Einstellungen und nativer Peerzustand synthetisch; Systemzone fest Berlin, Anzeigezone bewusst davon abweichend, en-GB, h23. Erwartungswerte fest vorgegeben. 8 verschiedene Fälle an vier Quellkombinationen = 32/32 bestandene Bedingungen. Keine Wiederholung der früheren DOM-Suite und keine echte native Speicherung/Transportprüfung.

| Fall | Eingabe UTC | Anzeigezone | Erwartete lokale Anzeige | Trigger | Ergebnis (alle 4 Pins) |
|---|---|---|---|---|---|
| Jahreswechsel | 2026-12-31 23:30 | Europe/Berlin | 01/01/2027 00:30 | manual | 4/4 |
| Vorheriger Tag | 2027-01-01 00:15 | America/New_York | 31/12/2026 19:15 | auto_wifi | 4/4 |
| Viertelstundenoffset | 2026-12-07 01:20 | Asia/Kathmandu | 07/12/2026 07:05 | auto_connection | 4/4 |
| DST davor | 2026-03-29 00:59 | Europe/Berlin | 29/03/2026 01:59 | auto_wifi | 4/4 |
| DST danach | 2026-03-29 01:00 | Europe/Berlin | 29/03/2026 03:00 | manual | 4/4 |
| Fold früher | 2026-10-25 00:30 | Europe/Berlin | 25/10/2026 02:30 | manual | 4/4 |
| Fold später | 2026-10-25 01:30 | Europe/Berlin | 25/10/2026 02:30 | auto_connection | 4/4 |
| Jahreswechsel Tokio | 2026-12-31 15:00 | Asia/Tokyo | 01/01/2027 00:00 | auto_wifi | 4/4 |

Der konfigurierte auto_wifi-Wert wurde absichtlich entgegen dem tatsächlichen Trigger gesetzt. Alle Ausgaben enthielten die erwartete manuelle/automatische Kennzeichnung. Die beiden Fold-Zeitpunkte haben dieselbe lokale Uhrzeit; die Speicherung des absoluten Zeitpunktes wurde hier nicht geprüft.

## Quellbindung

| Datei | Release-Blob | Main-Blob |
|---|---|---|
| Linux anwendung.js | f61b99afa2011f57b0d504378ef008bb3cbe2bd3 | 3f2420aaedaf2c09973a8ae5ed0c4ce3ad7f587e |
| Windows anwendung.js | 234660842c215f55f3374da28e3821bf12de8b7f | 78b24898c9c254d19c5447cb1540ac8a271a9031 |
| port-runtime.js | 7e0ca24525e52a7f24c10f3386bcec64b479320b | gleich |
| resolver.js | 2a648a8fb13ecd9c3510f9fa62445dc641d5b204 | gleich |
| tzdb-2026egtz.json | cf0c185e37becc1dd50bd9b7f3bcbac0e04dc0af | gleich |
| provenance.json | 4c51f5991e7d44a5ca06744c96515f1076807db4 | gleich |
| Linux stil.css | aff9c727c47ca126cb3cf462de199e718b538513 | gleich |
| Windows stil.css | ca749d7823ebe2f32ac315de0c53cfdab19632cb | eca91f9765af0a59d37a84f51fcfdc1a4f96ff04 |
| phone-personal-status-ui.cjs | 220c74f529846f66dfad193f76c9906a9c32a979 | gleich |
| test_personal_success_status.py | 4a0d873477bfb095bb9db6d8bd76f88cfbf37f94 | gleich |
| TelefonStore.SyncStatus.cs | 66aafc4d929460778a9e42b4d1e1814cb77d537a | gleich |
| PersonalSyncSuccessTests.cs | 88047fd307c2e36008bae4e4f02fed63d7cfb821 | gleich |

9/12 vollständige Dateipaare blobidentisch. Alle vier entnommenen Methoden sowie baueGeraeteStatusKoerper über alle vier Webpins textgleich. Geräte-CSS zwischen .geraet-dialog { width: min(500px und .telefon-medien { nach Kommentar-/Leerraumnormalisierung über alle vier Pins gleich. Vorhandene native Testdateien gelesen, **nicht erneut ausgeführt**.

## Einstufung / verbleibender Nachweis

P2 – für den geprüften Anzeige- und Zeitformatierungspfad keine neue Regression festgestellt; ursprüngliche Quellkorrektur nicht neu entwickeln. #375 bleibt offen für die tatsächlich installierte Linux-/Windows-Oberfläche und physische Notes-Verbindung: echtes bestätigtes Sync-Ende, manuell/automatisch, Offline/Refresh, Wiederöffnung, Fehlversuch ohne Fortschreiben des letzten Erfolgs, Pairing-/Granterhalt und Notes-Falt-/Fokusverhalten. Keine Paketinstallation, keine Freigabe, keine physische Prüfung in diesem Lauf; Android-Quellzwischenstand nur aus Issue-Kommentar, nicht neu abgenommen. Keine neuen Patches, keine Produkt-main-Änderung. #128/#938 und Medien-Worker separat.

Der ergänzende Repro-Code `375-status-zone-probe.cjs` bildet die ausgeführte V8-Methodenprobe für einen lokalen Git-Checkout nach; diese neu verpackte Datei wurde nicht separat ausgeführt.
