# Magnolie #785 – ExactBook Unicode-Integrationskandidat (26.12.2026)

Basis: GitHub main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0. Der Originalpatch aus Issue-Kommentar 8025915141 (SHA256 04234babc5638ac6005ed0ba2f1bb9b66ef32efcc169c1becaa4796e8f812b39) blieb produktseitig bytegleich. Vergleich mit 8078502912 (25.12.): dort war die reguläre Helper-Projektion noch offen. #785 letzte öffentlich sichtbare Teilreservierung 8078418031 war durch 8078502912 beendet. #121/#1387 und zugängliche Git-Refs geprüft; öffentlich sichtbare Codex-Berichte zu privaten Kandidaten geprüft, der private Arbeitsbaum selbst war nicht zugänglich. Kein Swift-Patch, keine Änderung an privaten Kandidaten.

## Zielblobs
- ImportHelper/archive_exact_book.py: 808f3db83f37568dc28a051740811e27929df210 → ead71c320031fadca46fe69e432fd3668d2be572
- tests/test_archive_exact_book.py: 902c44d8cb9b7c94fb6e60d6108d4512fdef7626 → 8dbca37424d178f793073977fc2a4cff6fd21119
- tests/test_import_helper.py: b9b721ecec2d8b5ac8129b5b1e80b48e6b5af2a0 → f5b75e6859a169f97901a1fbe34d629087919df3

Integrationspatch SHA256 9b17de5609459396f39b765e50a69e24594bc3c48f2683b50c44d7d850d7920e. Git apply --check, Anwendung, diff --check, Rücknahme, sauberer Originalbaum, Wiederanwendung im echten Sparse-Checkout und identischer Patchdigest nach Wiederanwendung bestätigt. Änderung beschränkt auf drei Dateien.

## Tatsächlich ausgeführt – Debian 13, Python 3.13.5
- ExactBook 14/14 Testmethoden, davon 4 neue; innere Grenze 5461, nächste Abschnittsgrenze und 65536, Unicode-Schlüssel und Werte, fest erwartete kanonische Bytes und SHA-256, Duplikat-/Surrogat-/Größen-/Token-/Trennungsregeln. Originalcode mit neuen Tests: nur die Fragmentzählungs-Methode rot (9 Subtests), übrige 13 Methoden grün; kein semantischer Originalfehler behauptet.
- ArchivePayload 12/12 Testmethoden, echte Original-Fixtures Linux/Windows.
- ImportHelper 23/23 Testmethoden einschließlich 1 neuer, tatsächliche isolierte Python-Helper-Prozesse, exakter Unicode-Receipt, falscher Hash, maskiertes Token, gewöhnliche Hash-Domäne und manipuliertes Modul werden abgelehnt. Die bestehende vollständige Suite wurde im echten Git-Checkout mit unveränderter Desktop-Oracle geladen. Der erste Versuch im unvollständigen rekonstruierten Quellbaum scheiterte an fehlendem Desktop-Modul, danach vollständiger Checkout und alle 23 grün.
- Regulärer Projektor und --verify je für Original und Kandidat erfolgreich; 1206 generierte Dateien, 597 Zeitzonen, 38 Eingaben. Nur archive_exact_book.py bzw. sein Manifestdigest unterscheiden sich; alle übrigen 1205 generierten Dateien und übrigen Manifestfelder identisch. NativeValidation bleibt false. Pinned phonenumbers 9.0.38, SHA256 f3cbeb1a42bf226060c60fc6277f5431755d325eddc23fbf2c72ef7e156113c6, über Originalvorbereitung geladen. GNU msgfmt 0.23.1 lokal aus Debian-gettext-Paket entpackt, keine Änderung der Produktabhängigkeiten. Der erste Projektorversuch fehlte msgfmt, korrigiert und vollständig erfolgreich.
- Syntaxprüfung und Git-Whitespaceprüfung grün. Keine Leistungsmessung in diesem Lauf; Messwerte aus 8025915141/8078502912 sind separate frühere Belege, keine Gesamtimportzeiten.

## Reproduktion
In einem sauberen Git-Arbeitsbaum auf obiger Basis:
  git apply --check magnolie-785-exactbook-integrationspatch.patch
  git apply magnolie-785-exactbook-integrationspatch.patch
  python3 magnolie-organizer-macos/tools/project_import_helper.py --prepare-dependencies
  python3 magnolie-organizer-macos/tests/test_archive_exact_book.py
  python3 magnolie-organizer-macos/tests/test_archive_payload.py
  python3 magnolie-organizer-macos/tests/test_import_helper.py
  python3 magnolie-organizer-macos/tools/project_import_helper.py --output /absoluter/leerer/testordner
  python3 magnolie-organizer-macos/tools/project_import_helper.py --output /absoluter/leerer/testordner --verify
Voraussetzungen: reguläre Linux-Desktop-Testabhängigkeiten, GNU msgfmt, Python, geprüfter Wheel-Cache. Keine bestehende private Kandidatenänderung blind überschreiben; Original-/Kandidatblobs vergleichen.

## Offen (separat)
Native macOS-Tests Intel und Apple Silicon mit tatsächlichem Paket-Helper/Prozess, Auswahldialog, verschlüsseltem Gesamtarchiv, Receipt, Restore, SaveACK, Wiederöffnung und großem realitätsnahen Archiv. Keine installierte Abnahme, kein Apple-Benchmark, kein Main-Merge, kein Release. Issue #785 bleibt offen.
