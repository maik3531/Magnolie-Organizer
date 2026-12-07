# #392 – Ein-Versuch-Grenze der Linux-PC-Backup-Leerlaufwartung

07.12.2026. **P2, reproduzierter begrenzter Funktions-/Ressourcenfehler, Teilpatch, keine Gesamtfreigabe.**

## Basis und Koordination

main e002438e3594f0102c76f7ca9370ab6602b55584, v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b; vollständiger Produktblob 6a3da7993efb6395eee7e8d5c9ea5016702f4810 auf beiden Pins identisch. Sieben vollständig gelesene Release/main-Dateipaare waren identisch: magnolie_media_backup_idle.py, magnolie_media_retention.py, magnolie_media_backups.py, media-backup-locations.md, DeviceFileBackupCatalog.cs, DeviceFileBackupRestore.cs und test_media_backup_maintenance.py. Zusätzlich Codec- und bestehende Vertrags-/Testpfade gelesen. Vorhandene Codex-Lieferungen #392, 1549ca56, ab2726ae und 0077269b erhalten; #936 arbeitet an Android-Blockaufnahme, keine Überschneidung mit diesem lokalen Linux-Wartungskontroller. Keine passenden separaten Issues/PRs zur Komprimierung gefunden. #392 bleibt Fachissue; Reservierung #issuecomment-7469655746.

## Reproduktion und Fix

NativeMediaBackupMaintenance.run_once schreibt attempted vor compress_one hoch; nach einer Exception prüft der Handler weiterhin active() und erhöht held, fällt aber in die nächste historische Quelle. Der Vertrag begrenzt auf einen tatsächlichen Versuch pro Pass, bis 16 geprüfte Quellen, maximal 400 MiB je Kandidat und 60 s. Bei 16 simulierten scheiternden Kandidaten wurden 16 Komprimierungsaufrufe statt eines ausgelöst; bei Fehler + Erfolg zwei im selben Pass. Dies sind Aufrufzahlen, keine gemessenen CPU-/I/O-Zeiten. Korrektur: Fehler nach einem verbrauchten Versuch beendet den Pass mit held; active() bleibt davor (Abbruch/Widerruf propagiert), Fehler VOR Versuch dürfen weiter zur nächsten Quelle. Der Cursor bleibt auf der nächsten Quelle; erfolgreicher und unprofitabler Pfad unverändert. Kein Eingriff in Datei-/Katalog-/Retention-/Löschautorität, keine neuen Berechtigungen oder Dialoge.

## Tatsächlich ausgeführte Nachweise

Python 3.13.5, AST-Extraktion der exakten Wartungsklasse (2907 Zeichen / FNV-1a a25c8c92 identisch zwischen lokalem Klassentext und Remote-Quellausschnitt); SHA-256 Originalklasse 6c75fdc15a9e65be3da6ea958c863bf492c1357b434b714032f13de17f536184, Kandidat 05052922a9769aa781b5dacd1a53cd01eaec0d203ac529254d832603b217c825. Kontrollierter Host mit synthetischen Katalogen/Permit/Clock, nicht die tatsächlichen SQLite-, XZ-, GTK- oder Dateipfade.

| Test | Original | Kandidat |
|---|---|---|
| Fehler beendet Pass und nächste Quelle folgt beim nächsten Lauf | FAIL (2 statt 1) | OK |
| 16 fehlernde Quellen | FAIL (16 statt 1) | OK |
| Offline-/Metadatenfehler/leer/zu groß vor Versuch | OK | OK |
| Erfolg und fehlende Ersparnis je ein Versuch | OK | OK |
| Abbruch nach Fehler propagiert | OK | OK |
| Höchstens 16 Quellen ohne Versuch | OK | OK |

Original: Ran 6 tests, FAILED (failures=2), Exit 1. Kandidat: Ran 6 tests, OK, Exit 0. Probe SHA-256 c87229e9656a9cb6a3aa90bb0026b9bad2493fe942f4cb3b8996d9e6d0451291. Patch SHA-256 2fe18fdf7466ae3acca18f37384e7c8c4fec9e45dabc4f4627dd5e9d16a58547. Ein Hunk auf beiden vollständigen Quellpins textuell vorwärts/rückwärts eindeutig geprüft; git apply --check, apply, cmp und reverse/check/cmp am extrahierten Originalklassentext erfolgreich (kein vollständiger Git-Checkout: DNS blockiert).

## Übernahme / verbleibender Umfang

[Einzelpatch](392-maintenance-budget.patch), [ausgeführte Reproduktionsprobe](392-maintenance-budget-probe.py).
Im isolierten Checkout zuerst `python3 patches/open-issue-review-2026-12-05/392-maintenance-budget-probe.py magnolie-organizer/bin/magnolie_media_backups.py` (zwei erwartete Fehler ohne Patch), dann Patch anwenden und gleiche Probe ausführen. Ergänzend echte vorhandene test_media_backup_maintenance.py, test_media_backups.py und test_media_retention_policy.py am integrierten Stand ausführen; neuen Mehrkatalog-Fall mit echter Fehler-/Rücklese-Injektion ergänzen. Diese Suiten wurden hier NICHT ausgeführt; keine native Abnahme, kein physischer Datenverlust behauptet. Kein Produkt-main-Merge. Weiter offen bleiben automatische Ablauf-/GC-Bereinigung, Windows-Wartungsanbindung und echter Rückweg/Zuordnungen/Paketabnahmen; keine Doppelarbeit an #936/#937.
