# 07.12.2026 – #641 Aktivierungsgrenze und #380 integrierter Einzelausnahmepfad

Basis: main e002438e3594f0102c76f7ca9370ab6602b55584; v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Live-GitHub-Releaseliste und Assets (30er-Abfrage) bestätigen v2.0.34 (05.12.2026 10:18:36 UTC, weder draft noch prerelease) für Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 Beta. Notes APK 1.0.22 aus v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a, Notes-Quelltag notes-v1.0.22 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. F-Droid öffentliche Suchkopie zeigt 1.0.21, vier Wochen alter Crawl; keine neue Live-F-Droid-Verifikation. Store laut #113 öffentlich, exakte signierte MSIX-Bindung und Play offen. Keine Binärprüfung.

## #641
[Issue](https://github.com/maik3531/Magnolie-Organizer/issues/641) offen, bei Abfrage ohne Kommentare. [#640 Teilabschluss](https://github.com/maik3531/Magnolie-Organizer/issues/640#issuecomment-6891334012) ausdrücklich kein produktiver Vollrückweg. Auf allen vier Pins (main, v2.0.34, v2.0.31, notes-v1.0.22) derselbe vollständige Baumwerk.kt-Blob 788b40187c9a2e0c5e6974e0e15093a2254688f4: L1283 originalEmpfang=null, L1288 explizite Ablehnung contact_original_return_not_enabled, L1642–1644 nur interne Testfabrik setzt Empfänger. Codesuche nach fuerOriginalRueckwegTest findet Produktdefinition und synthetischen Test. Windows BridgeDispatcher.NotesOriginal.cs (Blob 04c3064922df2851071d06233b7cd07675355f0e) L5/29–30/88/160/177 explizite native Injektion, kein Startup-/Renderer-Anschluss; NotesOriginalNegotiation.cs (74487af54adf639b33f3054804f5eb282a21f460) L31 draft1-Challenge. Beide auf main/Release identisch. Vertrag contracts/contact-original-return.md (406a4c26ff5206cf50bc7f68930a88b0caeb2666) ebenfalls identisch. Kein neuer Laufzeittest, keine Freigabe. Blocker bleibt echte autorisierte installierte Gegenstelle und Systemrechteprofil, danach erst Anwendungsaktion/bedingter Neustart mit unabhängigem vorhandenen Journalschlüssel und nativer Owner-/Quellen-/Rechteprüfung. Kein Flag-/Empfängerpatch, keine erneute Ausführung alter Tests; #641 bleibt offen.

## #380
[Issue](https://github.com/maik3531/Magnolie-Organizer/issues/380), [Codex-Übernahme](https://github.com/maik3531/Magnolie-Organizer/issues/380#issuecomment-7256291640), [historischer Handoff](https://github.com/maik3531/Magnolie-Organizer/blob/f2c98b98e2c8549ce85689bb02feec95e1b397a8/patches/codereview-waste-exceptions-2026-11-29/waste-exceptions-380.patch) Blob 07d5b062d1a5f39cc0241e1457b87b6982e2c3c4. Je 3 Hunk-Nachbilder auf beiden Desktopquellen und beiden Pins textuell exakt vorhanden (12/12), keine Vorbilder. Keine erneute Anwendung. Codex meldete bereits Mint-WebKitGTK SaveACK/Wiederöffnung und Druck, nicht eigene native Prüfung.
 
Quellblobs:
- Linux main 3f2420aaedaf2c09973a8ae5ed0c4ce3ad7f587e, Release f61b99afa2011f57b0d504378ef008bb3cbe2bd3
- Windows main 78b24898c9c254d19c5447cb1540ac8a271a9031, Release 234660842c215f55f3374da28e3821bf12de8b7f

Neue unabhängige V8-Hostprobe an den tatsächlich entnommenen neun JS-Funktionen; importierte Vorkommen und DATEN sind kontrollierte Doubles. Je Pin 6/6 Bedingungen (24/24 insgesamt):
1. zwei unterschiedliche Mülltypen unabhängig auf denselben Ersatztermin verschieben;
2. nur eine Ausnahme wiederherstellen, andere bleibt erhalten;
3. nach 1024 Ausnahmen weitere Anlage ohne Mutation ablehnen;
4. am Limit nach Entfernen wieder hinzufügen;
5. 1024 Ausnahmen bei JSON-/Ausnahmennormalisierung und Projektion erhalten;
6. importierte Einzeltermine ignorieren fremde manuelle Ausnahme und verweigern Mutation.

Keine automatische Feiertagsverschiebung. Kein neuer Produktfehler im geprüften Modellpfad. Repro: 380-waste-limit-probe.cjs mit Checkout-Dateien als Argumente; dieselben Prüfschritte wurden in V8 direkt auf GitHub-Dateitext ausgeführt, die verpackte Node-Datei nicht separat ausgeführt. Kein vollständiger Buchnormalisierungs-, DOM-, Druck-, native Paket- oder Porttest. Frühere eigene Label-Reservierung (7256621447) ist separat und wird nicht überschrieben; zwei gleich bezeichnete Datumsfelder weiterhin im Hauptquellstand sichtbar. Historische Kommune/Jahr/Datei fehlt, Mac/Tablet und native Windows-Abnahme offen. Keine neue Produktänderung, kein neues Issue, kein main-Merge, kein Release.
