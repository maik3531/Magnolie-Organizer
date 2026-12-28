# #441: reguläre Windows-CI erfolgreich und gemeinsamer Desktop-Kandidat – 28.12.2026 22:53

Basis main `ff53cad1b4c9509b4017e833a09f685d98ba270f`, ein neuer Mediencommit gegenüber ae25330c71, drei gegenüber 20b34fe22, jeweils Fast-forward, keine betroffene #441-Datei geändert. 17 Releaseobjekte erneut per GitHub-API geprüft, Desktop/Handbuch 2.0.34 veröffentlicht 05.12.2026, v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b; Notes 1.0.22, v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c; Mac/Tablet 1.0.1 Beta (Assets v2.0.34). Folge-Tags v2.0.35/notes-v1.0.23 nicht vorhanden. Offene API-Objekte 100+22, 121 Fachissues/1 PR (#1351). AGENTS.md, ARBEITSSTAND.md, #113, #441, #278, #958 und jüngste Übergabe gelesen. Gesamtabschluss nicht erreicht.

## Neue belegte reguläre CI
[Windows 52373714492 / Build 161996230094](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52373714492/job/161996230094) @ 5bbbd4e8f6c6dfd8c40ff5ded98b09064410b960: completed/success, beide Jobs success. Aus dem Originalrohlog:
```
2026-12-28T20:07:42.2787453Z TARGETED CoreTests --only END passed=12 total=12 failed=0 (Teilprüfung)
2026-12-28T20:08:59.3129820Z TARGETED Windows web --only END passed=15 total=15 failed=0 (Teilprüfung)
2026-12-28T20:27:21.3335096Z SCOPE441 cases=16 passed=16 failed=0
2026-12-28T21:01:22.8322246Z CoreTests: 670/670 Gruppen bestanden.
2026-12-28T21:13:29.7454161Z 173/173 test programs passed
2026-12-28T21:14:38.7917987Z HOSTED SOURCE package-context sha256=74C984E57DDB3F7332ADF0ECC649D938FB083958557C2ABA556E3E420EDA0A65 elapsedMs=4532660
2026-12-28T21:14:38.8301832Z WARNING: HOSTED TRANSPORT: WINDOWS-ANWENDUNGSSELBSTTESTS NICHT AUSGEFÜHRT. Native Prüfung erforderlich.
2026-12-28T21:14:55.0893624Z HOSTED SOURCE output-validated sha256=74C984E57DDB3F7332ADF0ECC649D938FB083958557C2ABA556E3E420EDA0A65 elapsedMs=4548958
```
Unsignierter Transport-ZIP-Bau und Web-Artefaktaudit success. Paketkontext-Hash, nicht ZIP-Prüfsumme. Nur Artefakt 18081079306 Windows-GUI-preflight-probe-evidence gelistet; Transport-ZIP nicht hochgeladen, Signierung/Installer und native Anwendungsselbsttests übersprungen. Laufzeitprüfungen gelten ausschließlich für 5bbbd4e8, nicht für neuen kombinierten Kandidaten. Keine Wiederholung unveränderter Einzeltests.

## Gemeinsamer Kandidat
[30404872939d3497b9c2b71a81eb23f1ec635805](https://github.com/maik3531/Magnolie-Organizer/commit/30404872939d3497b9c2b71a81eb23f1ec635805) auf `review/dav-441-integrated-20261228`, genau ein Commit direkt auf obigem main. Fünf historische Diffdateien plus nativer Scope-Kandidat. Ursprüngliche Textprobe: 14/16 bestehende Hunks direkt eindeutig, zwei neue Python-Pfade abwesend, zwei Kontextüberlappungen: ContactSyncModels.cs und SyncCommitProjectionTests.cs. Erster alter Hunk würde ohne Anpassung den neuen Kontakte-only-Zweig nicht enthalten; zweiter die neue JournalScope441Tests-Aufrufzeile. Eng begrenzte Kontextanpassungen: Kontakte-only-Schutz unverändert vor typisierter Jahrestags-Reconciliation, beide Testaufrufe erhalten. Danach 16/16 bestehende Hunks einmalig angewendet, 8/8 bestehende Dateien nach Umkehrung vollständig textgleich mit Scope-Kandidat, zwei neue Testdateien mit deklarierter Zeilenzahl. Erstes Blob-Sammelverfahren erreichte Werkzeugaufruflimit; in drei getrennten Gruppen erfolgreich gespeichert. Kein git apply oder Laufzeittest aus Textprobe abgeleitet. 
15 erwartete Baumdateien (13 Produkt-/Testdateien, 1 isolierte Review-CI, 1 README) und Dateimodi rückgelesen, Branch-Head und Vergleich gegen main (ahead 1 / behind 0) bestätigt. Identische drei Scope-Dateien BridgeDispatcher.Sync.cs, NextcloudSyncJournal.cs, JournalScope441Tests.cs aus 5bbbd4e8. 
[README](https://github.com/maik3531/Magnolie-Organizer/blob/30404872939d3497b9c2b71a81eb23f1ec635805/patches/review-441-integrated-20261228/README.md).
Neue exakt gebundene CI bei letzter Abfrage:
- [Linux kombiniert 52394860196](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52394860196), linux in_progress.
- [Windows regulär 52394860173](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52394860173), GUI-Preflight und Build in_progress.
- [Guard 52394860154](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52394860154), beide Jobs in_progress.
Keine grünen Resultate für neue Revision behauptet. Eigene eng begrenzte Reservierung [8165576838](https://github.com/maik3531/Magnolie-Organizer/issues/441#issuecomment-8165576838) für Zusammensetzung und deren laufende CI; nicht konkurrierend wiederholen. Keine Änderungen an Produkt-main oder Release. Nächster Schritt exakt diese CI auswerten, bei Bedarf korrigieren; tatsächlichen Bridge-/Legacy-/SaveACK-/Wiederöffnungspfad separat nachweisen; vollständiger bidirektionaler typisierter DAV-Adapter bleibt offen. Lokaler Git-DNS-Fehler, kein lokales dotnet; keine installierte GUI/Providerabnahme. #278/#958 nicht doppeln. Neue eigenständige bestätigte Befunde gemäß 20.12.2026 nach Dubletten-/PR-/Codex-Prüfung zulässig; älteste freie nach Erstellungsdatum, schwere Blocker begründet vorziehen. Kein Gesamtabschluss, keine Pause.
