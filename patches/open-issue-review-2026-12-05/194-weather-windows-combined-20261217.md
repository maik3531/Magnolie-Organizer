# #194 – Windows-Wetter: kombinierte Quelllieferung (17.12.2026)

Basis `075f4d883fa1d2cb565fdb4849927329a3e607bc`, Release v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026; 17 REST-Releases frisch gelesen), Notes 1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c, macOS/Tablet 1.0.1 weiterhin als Beta geführt. Älteste 25 offene Fachissues und 15 PR-Suchergebnisse nach Erstellungsdatum geprüft; #128/#691 offen, keine vollständige Inventarneubewertung.

Die drei bereits übergebenen Kandidaten werden **anstelle** der drei Einzelpatches einmal gemeinsam angewendet, ohne neue Produktlogik oder neue öffentliche Tools:
- `194-weather-windows-cancellation-20261217.patch` (Blob 43f607e29612e1b557f33a454011f12f558ba70b)
- `194-weather-windows-context-20261217.patch` (Blob fdbcd322c758841dda75d8e5f0095ceae1c329ec)
- `194-weather-windows-queue-abort-20261215.patch` (Blob cb667f95c7d3899b503ece1da6e3e9e391caf80a)
Kumulativer Patch [194-weather-windows-combined-20261217.patch](194-weather-windows-combined-20261217.patch), Git-Blob `9ee01c79e2e45e02bc981e09cbab21c54103ae37`.

Tatsächlich ausgeführte Quellprüfung: 10 vollständige eindeutige Hunkkontexte, 6 nicht überlappende Dateien, 6/6 exakte Vorwärts-/Rückrekonstruktionen am vollständigen main-Quelltext. Hunkanzahlen erneut aus dem kumulativen Patch gelesen; nur BridgeDispatcher-Hunk um +3 Zeilen verschoben, Hunkinhalt unverändert.
- `magnolie-organizer-windows/WeatherRequests.cs` (main-Blob 59f1062e03e9d3b58f3487dde94aebd9e8a15056): @@ -7,11 +7,14 @@; @@ -26,7 +29,9 @@; @@ -39,11 +44,18 @@; @@ -81,9 +93,11 @@
- `magnolie-organizer-windows/tests/WeatherRequestsTests.cs` (main-Blob 11bc61a8839d30eea93f98f9f53518c7935a88e7): @@ -21,8 +21,96 @@
- `magnolie-organizer-windows/WeatherLocation.cs` (main-Blob ee19611d5e3a805d8c2a4483cbae0bf3de2e893b): @@ -1,3 +1,7 @@; @@ -45,3 +49,67 @@
- `magnolie-organizer-windows/tests/WeatherLocationTests.cs` (main-Blob c28b2390137ce798634b2feee394bf9f32b29537): @@ -56,9 +56,59 @@
- `magnolie-organizer-windows/BridgeDispatcher.cs` (main-Blob 29e1a45af19defd8667682452b4b0096d4a2c64f): @@ -117,13 +117,16 @@
- `magnolie-organizer-windows/tests/BackgroundLifecycleTests.cs` (main-Blob 51789f0bbed57a5e628aea063c53e71747b15a2c): @@ -129,6 +129,10 @@

**Prüfgrenzen:** Kontextrekonstruktion in JS, keine lokale Git-CLI-Anwendung, kein C#-Compiler (.NET/csc/mono fehlen, Git-DNS blockiert), 0 neu ausgeführte C#-Tests. Die fünf Cancellation-Fälle, zwölf Kontext-Assertions und die vorbereitete statische Queue-Wiring-Assertion werden gemeinsam im bestehenden CoreTests-Pfad benötigt; keine native Reproduktion oder Providerabfrage, kein Dispatch/Toolregistrierung. Keine neue CI gestartet, da die unabhängige Dubletten-CI 50107090772 noch läuft. Dort Standalone-Archivschritt erfolgreich, Transport-ZIP in_progress; Build-Originalprotokoll HTTP 404 BlobNotFound, beide Rootmarker noch nicht belegbar. Original-GUI-Preflight-Log 154493875979: 66 Hosttests, 220 Assertions, native Vorprüfung BLOCKED (1028×749 Client, Arbeitsfläche 1024×728, benötigt 1200×700 Client), kein GUI-Pass.

Nächster ältester Schritt: Originalprotokolle der laufenden Dubletten-CI (beide Rootmarker) auswerten, danach vollständiger MCP-Dubletten-Auftragsvertrag; kumulierte Windows-Wetter-CoreTests in separatem koordinierten Lauf erst bei freier CI/geeigneter Laufzeit. Native Wetteradapter-Dispatch/Quelle/Freigabe/Abbruch und Budgetvertrag bleiben offen. Keine neuen Issues oder PRs, kein eigener Produkt-main-Merge oder Release.