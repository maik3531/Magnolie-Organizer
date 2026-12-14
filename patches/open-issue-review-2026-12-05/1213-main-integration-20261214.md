# #1213 – unabhängiger Übernahmeabgleich 14.12.2026

Main 437fd8f0a619d1e2025267d279219c09a03551a6, alter main 551e5f64c35245d341fbef74cc0d1a7e71abe2c5; [Compare](https://github.com/maik3531/Magnolie-Organizer/compare/551e5f64c35245d341fbef74cc0d1a7e71abe2c5...437fd8f0a619d1e2025267d279219c09a03551a6). Drei Commits: 4fb74a1d, a9be1cbb und Merge 437fd8f0. Sechs Pfade geändert; die beiden Produktdiffs enthalten nur den strukturierten Namensschlüssel. Modelltest-Blob 25a2a4f5625532f2475e20cd895317a74640f348; Windows-Runner ec50eba0fbfad59cf24f4a7f4eca2ef0f95e6668 registriert den Modelltest vor dem Dialogtest und lässt Versions-/Installerargumente weg.

## Tatsächlich ausgeführte Prüfung

Vollständiges Original-Testprogramm contact-duplicate-name-keys.js aus main, unverändert ausgeführt in V8. Node-Module durch kleine Testbrücken für assert (strict scalar, JSON-Gruppenvergleich), fs (vollständiger unveränderter GitHub-Produktblob), path, vm (Function-Kontext), CLI und console ersetzt. Tatsächlicher Produkt-IIFE ohne Startup; synthetische Kontakte. Kein eigener Node/Bun-/Dateisystem-/GUI-/Archiv-/Paketlauf.

| Basis | Linux Blob | Windows Blob | je Root |
|---|---|---|---|
| v2.0.34 a70e3f2e | f61b99afa2011f57b0d504378ef008bb3cbe2bd3 | 234660842c215f55f3374da28e3821bf12de8b7f | 7/14 |
| alter main 551e5f64 | 02405db081f5221aa63aa41a4ce550f9e66de08d | b7d016c7a121abe6c6f31d57ed02ae28700d9d41 | 7/14 |
| neuer main 437fd8f0 | 4f51bac17e7a5a4f9c595df2ce181c58c4bb4482 | b9deef4c3cc5a1b1a7e43f4533c6889c0219311c | 14/14 |

Alte Quellen: Exit 1; split, split reversed, leading separator, trailing separator, literal separator, two independent clusters, escaped quote/backslash rot; neuer main Exit 0, alle grün. Keine tatsächliche Nutzerlöschung. Codex-Node/Bun-/Archivlayout-Nachweise laut ARBEITSSTAND, nicht unabhängig wiederholt. [Fachnachtrag](https://github.com/maik3531/Magnolie-Organizer/issues/1213#issuecomment-7690326568); [Windows-CI](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49229037527) in_progress beim Abruf; [Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49229037676) success. Kein neuer CI-Start. #912: alter Notizschlüssel in beiden Release-/main-Roots direkt gelesen; Compare ändert ihn nicht. #917/privaten Fix nicht doppeln. #128/#691 letzte Kommentare gelesen; keine neue Transportkorrektur. Keine Produktänderung/Schließung.
