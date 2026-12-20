# #194 – kumulativer Desktop-JS-Abgleich auf main, 20.12.2026

Basis `b46c9c3238e030b5c5a628ca3eb0c72bf4177b96` frisch zweimal gelesen. Auditparent `286b5225dff6ac889ef823cfd59e1583eceb4227`. 17 Releases frisch per REST: v2.0.34 (05.12.2026, a70e3f2ee2cdaf3480757d9c871b3ac7f060820b) Linux/Windows/Handbuch, Notes 1.0.22 in v2.0.31 (notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c), macOS/Tablet 1.0.1 Beta im v2.0.34-Paketbestand. 160 offene REST-Objekte, nach Erstellung auf zwei Seiten (144 Fachissues, 16 PRs). #128/#691 offen, #912 geschlossen, keine neue fachliche Abnahme dieser Einträge; vollständige Einzelinventarneubewertung bleibt offen. Aktueller #194-Text, Kommentare einschließlich Reservierungen, #113, AGENTS.md und ARBEITSSTAND.md gelesen; Dubletten-/PR-Suche durchgeführt. Keine konkurrierende Implementierung für diesen abgegrenzten Rebase-Umfang gefunden; eigene Teilreservierung 7887063098.

## Lieferung
[Kumulativer JS-Patch](194-duplicate-desktop-js-rebase-20261220.patch) Git-Blob `43da8968cc2e23a491c7e21e3e40d4b9cb46677d`. **Einmal auf exakt main anwenden, nicht zusätzlich die enthaltenen alten Teilpatches.** Nur zwei Desktop-anwendung.js-Dateien; sämtliche zwischenzeitlichen main-Änderungen außerhalb der eindeutigen Kontexte bleiben erhalten. Keine neue Produktlogik. Nicht als vollständige #194-Lieferung kennzeichnen.

Der kombinierte Kandidat vom 17.12. [a66feabd](https://github.com/maik3531/Magnolie-Organizer/commit/a66feabdbc9bc1f2ff646ea07fa0285b266ca631) liefert je Webroot fünf Kontexthunks der früheren Editor-/ACK-Typ-/MCP-Snapshot-Buchbindungs-Patches (der kumulative Buchpatch ersetzt die frühere reine Fristvariante). Nur dessen zwei JS-Dateidiffs übernommen. Die damalige Testdatei und die [Root-Testkorrektur ddaccafd](https://github.com/maik3531/Magnolie-Organizer/commit/ddaccafd790e62493c41b6ae97d7efed97e0bf73) sind nicht Bestandteil dieses JS-Patches und separat für die spätere integrierte DOM-/Archivprüfung zu berücksichtigen. Danach die sieben bereits gelieferten Teilpatches in dieser Reihenfolge:
1. [single-pair](194-duplicate-single-pair-20261220.patch) – Blob `d8baff03b2fce1d88bf66ad6ce4adf3391559fd4`, [Probe](194-duplicate-single-pair-20261220-probe.cjs)
2. [owner-job](194-duplicate-owner-job-20261220.patch) – Blob `d2384236044ed563bb0246e4e9da6ace4cebb7e2`, [Probe](194-duplicate-owner-job-20261220-probe.cjs)
3. [exact-saveack](194-duplicate-exact-saveack-20261220.patch) – Blob `9ed3fa46fb403500931ddeb82fcf9dd9c132f306`, [Probe](194-duplicate-exact-saveack-20261220-probe.cjs)
4. [identity-collisions](194-duplicate-identity-collisions-20261220.patch) – Blob `8ede00870445ecc16aab77007bf94e07f1f5d4cf`, [Probe](194-duplicate-identity-collisions-20261220-probe.cjs)
5. [presnapshot-saveack](194-duplicate-presnapshot-saveack-20261220.patch) – Blob `9b8f0c507dab3adfa8b7852ca786d7c8d89cf136`, [Probe](194-duplicate-presnapshot-saveack-20261220-probe.cjs)
6. [contactperson-selflink](194-duplicate-contactperson-selflink-20261220.patch) – Blob `6955c33917efa7616d8c64fd6461d0764a164c71`, [Probe](194-duplicate-contactperson-selflink-20261220-probe.cjs)
7. [list-replacement](194-duplicate-list-replacement-20261220.patch) – Blob `f2e3cf8685f95bfd1c9ce6ada4054e00925cdd33`, [Probe](194-duplicate-list-replacement-20261220-probe.cjs)

## Tatsächlich ausgeführte Prüfungen
Vollständige aktuelle JS-Quellen: Linux Blob 106d795bd9a52dc7e3163f14e10a668153bef0b2, Windows bbaf01808922b580da830d1c78572448cee9a8af. Acht Stufen je Webroot. 17/17 alte Hunkkontexte je Root exakt eindeutig (5+1+2+1+1+5+1+1), nach jeder Stufe komplette Rückrekonstruktion und vollständige V8-Syntaxprüfung (16/16 Stufen). Neue kumulative Unified-Diff-Ausgabe je 8 Hunks (332 hinzugefügte/73 entfernte Zeilen), 2/2 exakte komplette Vorwärts- und Rückrekonstruktionen gegen den stufenweisen Kandidaten bzw. unveränderten main, zwei weitere Vollparser erfolgreich. Kein fuzzy Matching, keine manuelle Kontextänderung. Kein Git-CLI-Lauf, keine native/DOM-Ausführung aus dieser Kontextprüfung.

Die bereits gelieferten sieben ausführbaren Proben wurden mit den frisch rekonstruierten Quellen im V8-Host **auf der jeweiligen Zwischenstufe** erneut aufgerufen (die tatsächlichen Produktfunktionsauszüge und vorhandenen synthetischen Testfixtures, nicht die Node-Datei-CLI). Beide Roots liefern dieselbe Matrix:

| Stufe | Vorher je Root | Nachher je Root |
|---|---:|---:|
| single-pair | Vergleich | 33/33 |
| owner-job | – | 22/22 |
| exact-saveack | 5/10 | 10/10 |
| identity-collisions | 7/13 | 13/13 |
| presnapshot-saveack | 14/19 | 19/19 |
| contactperson-selflink | 6/13 | 13/13 |
| list-replacement | 8/11 | 11/11 |
| Summe der Nachher-Stufen | – | 121/121 |

242/242 Nachher-Fälle über beide Roots, **kein einheitlicher vollständiger End-to-End-Test der finalen kumulierten Revision**. Reproduzierte Vorher-Matrix entspricht den bisherigen Befunden, keine zusätzliche Produktregression aus diesem Lauf. Die Proben verwenden je nach Stufe kontrollierte Domain-/Session-/SaveACK-/Snapshot-/Timer-/Native-Doubles; kein echter GUI-, IPC-, Geräte-, Datenträger- oder Paketnachweis. Ausführbare Originalproben oben verlinkt; ältere native Journal-/SaveACK-Nachweise sind nicht erneut ausgeführt und nicht mit diesem JS-Rebase gleichzusetzen.

## Offene Restarbeit
Linux/Windows-native Journalpatches und deren bisherige Original-CI-Nachweise separat erhalten, nicht in diesem JS-Patch enthalten. Öffentliche ownergebundene MCP-Registrierung mit Tool-Katalog, Permission-/Bookguards, passenden 20-Sprachen und Handbuch, integrierte JS/native Vertragsverkettung einschließlich Windows-Brückennachweis, abschließende DOM-/Archiv-/CI-Prüfung auf gemeinsamer finaler Revision offen. Vor jedem nächsten Schritt aktuelle Codex-Zuständigkeit/main lesen. Kein main-Merge, kein Release, kein Abschluss/Pause. Eigene Teilreservierung 7887063098 nach Fachübergabe beenden. Nutzerfreigabe 20.12. für bestätigte eigenständige neue Befunde gilt; Altbestand keine Voraussetzung, grundsätzlich ursprüngliches Erstellungsdatum.
