# #441: gezielte native Snapshot-Herkunftsprobe vorbereitet (29.12.2026)

## Basis und Koordination
Main frisch `8398f48ccd2ffc720cc9b4eed4afe63b50f5fcfd` unverändert. 17 Releaseobjekte erneut über GitHub API gelesen: Desktop und Handbuch 2.0.34, Tag v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b; Notes 1.0.22, Release v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, Tag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c; Mac und Tablet 1.0.1 Beta als v2.0.34-Assets. Zwei Seiten offener Bestand 100+22, 121 Fachissues und PR #1351, nach Erstellung aufsteigend. Gesamtabschluss nicht erreicht. Fortsetzung, jüngste Übergabe, AGENTS, ARBEITSSTAND, #113, #441, jüngste #278/#958-Kommentare gelesen; eigene enge Reservierung [8173547850](https://github.com/maik3531/Magnolie-Organizer/issues/441#issuecomment-8173547850) angelegt und rückgelesen. Keine neue Produktkorrektur, keine Scope-Aufwertung.

## Testlieferung
[Commit cb37ee754964bbd446ad542ca69c263ea4b41cb5](https://github.com/maik3531/Magnolie-Organizer/commit/cb37ee754964bbd446ad542ca69c263ea4b41cb5) auf `review/dav-441-snapshot-origin-20261229`, direkter Parent 26f91e5de0f01cea4f2890436a72c7ab10e448bd; Ref mit erwarteter Elternrevision fast-forward aktualisiert. Genau drei Test-/CI-Dateien, Commitliste und Blobs rückgelesen:
- .github/workflows/review-441-snapshot-origin.yml: 972e8de85b00b0df069743fa70ffade698960e3b
- magnolie-organizer-windows/tests/Program.cs: 80482efba66b8365ca56ab204a28bb2135fefa28
- magnolie-organizer-windows/tests/Review441SnapshotOriginTests.cs: b1d26fe0b03bbcd162c0f8f2bf8babe5cb794666

Sieben neue synthetische Fälle am tatsächlichen RecoveryJournal, GesamtarchivService.ReadOriginalBook, NativeBookJson und RestoreSyncState.Prepare:
1. Zeitintervall liefert alte Transaktion trotz gleicher Epoche.
2. Inhalts-Deduplizierung liefert widersprüchliche Wahl trotz gleicher Transaktion und Epoche.
3. Inhalts-Deduplizierung liefert alte Epoche.
4. Frisches gewöhnliches Archiv erhält ausdrücklich leere Kalenderwahl.
5. Exaktes Archiv unterscheidet fehlende und leere Wahl.
6. Exakter Archivleser erhält falsche Transaktionskennung als historische Daten; kein Autorisierungsnachweis.
7. Restore-Metadaten erneuern Epoche und verwerfen alte Transaktionsbasis, ohne Archivbytes zu ändern.

Die erwarteten Ergebnisse sind Testhypothesen, keine bereits bestandenen Tests. Die Probe ändert keine produktive Wiederaufnahmeentscheidung und ist kein Patch zur Legacy-Wiederherstellung. Es werden nur temporäre Testverzeichnisse verwendet; keine echten Bücher/Konten. Unverschlüsselte Testarchive, kein GUI-/BridgeDispatcher-Aufruf, kein tatsächlicher vollständiger Restore und keine Providerabnahme.

## CI / nächste Fortsetzung
[Gezielter Windows-CI-Lauf 52444825836](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52444825836/job/162236439497) zuletzt in_progress, Checkout läuft; keine neue Kompilierung oder Testentscheidung bestätigt. [Reguläre Windows-CI 52444825754](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52444825754) in_progress, [Guard 52444825776](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52444825776) queued. CI exakt auswerten, bei Bedarf Testaufbau korrigieren; erst anhand nachgewiesener Herkunft Wiederaufnahme beurteilen, keine pauschale Rekonstruktion. Danach Linux-Bridge und typisierten DAV-Adapter. #278/#958 nicht doppeln. Eigene enge Reservierung für laufende Probe offen. Neue eigenständige bestätigte Befunde gemäß 20.12.2026 nach Dubletten-/PR-/Codex-Prüfung zulässig; älteste freie nach Erstellungsdatum, schwere Blocker begründet vorziehen. Kein Produkt-main-Merge/Release, keine Pause.
