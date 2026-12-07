# #948 – Shared-Web-MCP-Sync: kontrollierte Wartefensterprobe (07.12.2026)

Basis main e002438e3594f0102c76f7ca9370ab6602b55584; CI grün a85dd5c394a9097d9b8e688bddb8e187139c700b, rot ae92d2158c916545d78d962e445a639551cc856f laut Fachissue. Release v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Testblob 52f656acb0d600f7bce22867e6f73f86ae17a411 auf allen vier Pins identisch. 0 offene PRs bei Beginn; Suche mcp-sync-run fand u.a. #302 (anderer Mixed-Restore-Umfang), geschlossenes #826 (Kalenderidentität), kein identischer neuer Fix. #113 bestätigt Paketfehler, kein fertiges Transportpaket.

## Quellbindung
Vollständige anwendung.js auf beiden Plattformen und vier Pins abgerufen. Pro Plattform jeweils sieben identische Methodentexte auf allen vier Pins: mcpSyncDauerhaft, personalSyncHash, nachDauerhaftemSpeichern, mcpSyncStatusWert, mcpNativeAufruf, syncFertig, speichereJetzt. Linux/Shared-Web CI grün Blob 2238458be4fe31a58961fa7c53c378c112be31fd, rot und main 3f2420aaedaf2c09973a8ae5ed0c4ce3ad7f587e, Release f61b99afa2011f57b0d504378ef008bb3cbe2bd3. Windows CI grün 30a1317c33ecf88471f1ba3d1af43409a0237ad6, rot und main 78b24898c9c254d19c5447cb1540ac8a271a9031, Release 234660842c215f55f3374da28e3821bf12de8b7f. Änderungen zwischen CI-Pins betreffen auch Kalenderanzeige; Identität der sieben Methoden schließt mittelbare Unterschiede nicht aus.

Der Test wartet nach SaveACK nur zehn setImmediate-Runden; mcpSyncDauerhaft setzt data_saved und wartet auf asynchrones crypto.subtle.digest, bevor committing und die native Nachricht folgen. Zehn Eventloop-Umläufe sind keine Zeitgrenze. Kontrolliert zurückgehaltenes Hash-Ergebnis zeigt falsches vorzeitiges Ende des Originalwartefensters, auch wenn der Commit später korrekt kommt. Das ist ein belegter Testmechanismus, nicht der Nachweis, dass genau dieser die ursprüngliche Windows-CI-Störung ausgelöst hat.

## Lieferung
Ein reiner Testpatch 948-save-wait.patch: phasenbasierte Wartebedingung, monotone 5-s-Grenze und 5-ms-Timer nur ohne ausstehende Save-Anforderung, Fehlermeldung mit Modus/Anzahl und Commitbeobachtung. Bestehende Commit-Transaktions-, negative und Callback-Assertions bleiben erhalten, globaler 30-s-Watchdog unverändert. Kein Produktfix, keine pauschale Timeout-Erhöhung für das Produkt. Vier vollständige Testquellen: Kontext-Hunk vorwärts/rückwärts textuell geprüft. Keine echte git apply Prüfung, kein JSDOM-Lauf, kein CI-Rerun und keine native Abnahme.

## Tatsächlich ausgeführte kontrollierte Probe (Node v22.16.0)
Originalmethode mcpSyncDauerhaft aus dem oben genannten Quellstand mit simuliertem SaveACK/Native-Callback und kontrolliert verzögerter Hash-Freigabe, danach reale Node-WebCrypto-SHA256. Hash-Kanonisierung, Status-RPC und Native-Bridge sind Doubles. Probe nutzt 100 ms statt 5000 ms, 35 ms synthetische Freigabe und explizite Gate-Freigabe im Altfall. Keine Messung realer SHA-Laufzeiten. Sechs Szenarien bestanden:
```
success original: old wait exhausted before valid commit; later completion observed
success candidate: candidate wait observed correct state and retained commit/negative checks
commit_rejected candidate: candidate wait observed correct state and retained commit/negative checks
provider_error candidate: candidate wait observed correct state and retained commit/negative checks
no_journal candidate: candidate wait observed correct state and retained commit/negative checks
timeout candidate: permanently held hash produces bounded diagnostic, no false commit
6/6 controlled scenarios passed; no JSDOM/native package test
```
jsdom fehlt (MODULE_NOT_FOUND); Git-DNS github.com nicht auflösbar. Nächster Schritt: Original und Kandidat in vorhandener CI auf beiden exakten Webkopien und beiden CI-Pins ausführen, Phase/Mode bei Fehler erfassen; anschließend tatsächliches Windows-Paketgate erneut, auch Linux-Quelle prüfen. Wenn committing weiterhin ausbleibt, SaveACK-/Hash-/Buchidentitätsübergang mit echtem DOM untersuchen. Nicht als Produktfehlerkorrektur oder fertige Paketfreigabe einstufen.

Ausgeführte Probe: [948-save-wait-probe.cjs](948-save-wait-probe.cjs), Git-Blob 238ffde831c48f9b5a8342641800cae1038cfccb (identisch zum lokalen git hash-object); SHA-256 733c0f34f9551871e882e6f9260285af9904c8216ef24c458ea39696fece7ac3. Der enthaltene mcpSyncDauerhaft-Methodentext wurde exakt gegen main rückverglichen.
