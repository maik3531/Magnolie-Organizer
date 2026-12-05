# #295 / #326 – Aktualitätsabgleich 05.12.2026

## 05.12.2026 – #295/#326: Diagnose- und Profilschutz erhalten, historische Ursache und native Isolation offen

**92 offene Issues: 23 mindestens teilweise fachlich neu bewertet, 7 dokumentierte Nachfolgezuordnungen ohne eigene aktuelle Quellprüfung, 62 reine Inventur.** Main `76c02c0dd4c39349ec91c97dc566b9318927b698`; Desktop/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 aus v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, direkte Notes 1.0.22 unter v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a. Release-/Assetmetadaten und beide Tag-Commits frisch gelesen; Store laut #113 in Zertifizierung, F-Droid nicht separat geprüft. 0 offene PRs, Seite 2 der Issues leer; Nummern unverändert.

[#295](https://github.com/maik3531/Magnolie-Organizer/issues/295#issuecomment-7445514844): alle drei Dateien des 0d0f3d97-Diagnosefixes weiterentwickelt, aktuelle Digest-/Testdateien auf Tag/main jeweils blobidentisch. Vollständiger kanonischer Envelope-Hash, Feldhashvergleich, begrenztes ReadShared und synthetische Regressionen vorhanden. Historische Ursache ohne alte Kopie nicht nachweisbar, kein Produktfehler oder Datenverlust daraus ableitbar. [#326](https://github.com/maik3531/Magnolie-Organizer/issues/326#issuecomment-7445515214): zwei der vier 0d13d340-Dateien auf allen drei Pins blobidentisch; fünf Bridge-Guards und Autostart-Guard weiterhin vorhanden. Kein erneutes Einspielen alter Fixes; separate OS-Identität, Schreibrechtsverweigerung, GUI-/Runtime-/Host-/Task-Nachweis offen. #291/#312 geschlossen, historische Ursache separat. Nur Quellprüfung, keine privaten Dateien, keine C#-/Native-Ausführung, kein neuer Patch. [Prüfmatrix](open-issue-review-2026-12-05/PRESERVATION-295-326.md).

[Inventar](open-issue-review-2026-12-05/INVENTAR.md) / [JSON](open-issue-review-2026-12-05/issues.json). Nächster unabhängiger P1-Aktualitätsabgleich: #53 TuxedoOS-Absturz/Hänger, vor Arbeit frischen Thread und vorhandene Grafik-/Paketpfade prüfen; bei Reservierung nächstes freies P1. Keine Schließung, keine Produkt-main-Übernahme, kein Release, keine Pause.

---


## Blobbindungen (historischer Fix / Release v2.0.34 / main)

| Datei (magnolie-organizer-windows/) | Historisch | Release | main |
|---|---|---|---|
| tests/PeerContentReadOnlyProbe.cs | 7c4c483dd433684dff4948bafaf4c3064bc0df23 | 84b4eee928a7a3282db27b1b0adcceb100414a75 | identisch Release |
| tests/AtomicStoreTests.cs | 97ea09846492fd393d9ca3eab30646d456122a96 | bd9384fa936102660c45472bad9c1c6a7436a909 | identisch Release |
| tests/Program.cs | aa935083ea1c7c660f21fa4f6c0c214526a22ebc | 9f56ac8da75e21ccec5161a234f610570d69ae05 | 3eeaa1b5471d5771f332b33293693ac1a4e588a5 |
| BridgeDispatcher.Sync.cs | 4ec8b78a5354775ca3702702198c2181b98f9ca5 | e490cfbaedd64090860582abb3f0acd10863b9aa | 7bdcb936d8e09396f26adb806fdfb18856480bd5 |
| MainForm.cs | ed74ac1cca72d4917a77eea8a050150e7a0013c0 | 29b3152f01e3f1f336ae07d77423878d0bc8fd59 | 7d542060e4c77b435b857ba11ffd217de0b59191 |
| WindowsPaths.cs | 05f88d63c58372c68775da8e357a193a317ee6aa | identisch | identisch |
| tests/ManagedInternetAccountsTests.cs | 706e5cfe4af7de94a946b248a6620ebe674a3eaf | identisch | identisch |

Historische Fixes: [0d0f3d97](https://github.com/maik3531/Magnolie-Organizer/commit/0d0f3d977bc6496e773cde39c2b342c023637c89), [0d13d340](https://github.com/maik3531/Magnolie-Organizer/commit/0d13d3406b71c54734db3f490d4a164715a01cf1). Fünf ursprüngliche Bridge-Guardbedingungen und MainForm-Autostartbindung auf allen drei Pins textlich vorhanden. Sourcefence ist ausdrücklich keine OS-Authentifizierung. #291 und #312 geschlossen, spätere erfolgreiche isolierte Läufe erklären alte Hashänderungen nicht. Keine persönlichen Daten gelesen oder veröffentlicht, keine tatsächliche DPAPI-/ACL-/Windows-Ausführung. GitHub-Tags-Listenendpoint 400, beide konkreten Tags über Commit-Endpunkt erfolgreich aufgelöst. Keine Aussage zu Paketbytes. Suchabgleich Prüfsumme und direkte Vorgänger-/Nachfolgethreads gelesen. Keine neue Implementierung oder Tests beansprucht.
