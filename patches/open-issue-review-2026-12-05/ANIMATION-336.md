# #336 – Animationszuordnung / authentifizierte Buchkontinuität, 06.12.2026

https://github.com/maik3531/Magnolie-Organizer/issues/336#issuecomment-7456183348

## Basis und Quellbindung

- Main 1621618ce8307cc862e476506546d058cfd73833; Release a70e3f2ee2cdaf3480757d9c871b3ac7f060820b; historische Testbasis e7175d169afd62c094214363602397866f769608.
- Git-Trees vollständig (truncated=false); folgende 21 ausgewählte Blobs auf **allen drei** Pins identisch. Keine vollständige Checkout- oder Paketidentität behauptet. Telefon-Hauptdatei hat andere Blobs; nicht jede abhängige Datei wurde verglichen.

| Pfad | Git-Blob-SHA (alle drei Pins) |
|---|---|
| contracts/media-special-folder-relocation-draft.md | 224468c7f2918eed238a1c1b40dc99d053fc56cb |
| magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/telefon/NativeImageAnimation.kt | e71295ab1ef4052fc0c41460c8860482bcceca44 |
| magnolie-notes/app/src/test/java/io/gitlab/maik3531/magnolienotes/telefon/NativeImageAnimationTest.kt | 789e3f9cddf08f66c031ca32f765881ae96e6907 |
| magnolie-organizer/bin/magnolie_media_relocation_anchor.py | e1007604bf456d5f32be4785a883a3a994802ff2 |
| magnolie-organizer/bin/magnolie_media_relocation_journal.py | c6b31c736bec6d9750bcde2384c2d78081eb8a52 |
| magnolie-organizer/bin/magnolie_media_relocation_owner.py | bb206525af4caf326b8085d10cbeda2347ed183f |
| magnolie-organizer/bin/magnolie_media_relocation_record.py | 3d463ab5cd705dbc8791760cccf64365aeb0151d |
| magnolie-organizer/bin/magnolie_photo_relocation_dialog.py | c2b0993327a1d0a21109604ad43fef7af1437c34 |
| magnolie-organizer/pruefungen/test_animation_preferences.py | 0ec9585b1c757198047a126167c7973bc3ce3e0d |
| magnolie-organizer/pruefungen/test_animation_target_routing.py | 665251419fcd4471fd7498b1edd7e9ce10bca886 |
| magnolie-organizer/pruefungen/test_media_relocation_journal.py | 59968fc3bfca48496e24241d65dbb4486c45e7d1 |
| magnolie-organizer/pruefungen/test_media_relocation_record.py | 186d53192fda15c926fcc48d9c9b944d2d5a1921 |
| magnolie-organizer/pruefungen/test_photo_animation_layout.py | cf1d8677bc970e7b1011a8da6b8dcc9623bf5202 |
| magnolie-organizer/pruefungen/test_photo_relocation_dialog_native.py | 2b1334ccf78ab584e8121e6e469c660b93615188 |
| magnolie-organizer/pruefungen/test_photo_version_workflow.py | 28f598e32e5d0fdfeaad282aafe1c42cc6b07214 |
| magnolie-organizer/bin/magnolie_media_retention.py | bff6effeab77acd170143e983f729d82c9d8b014 |
| magnolie-organizer/bin/magnolie_photo_preferences.py | 95c2f07189199724eb5f298eaf85e21d875ce9bc |
| magnolie-organizer-windows/PhotoDestinationPaths.cs | f7cb031a384c814412fa223e544a48566a935491 |
| magnolie-organizer-windows/MediaSyncSettings.cs | 19d173141eb1183d0203cf3cb08f4d14b628547c |
| magnolie-organizer-windows/PhotoSyncPlan.cs | 8849f2c9d7667add53258b34d6f45981a3efccf8 |
| magnolie-organizer-windows/tests/PhotoDestinationPathsTests.cs | 565de76cf684c195fabcf7f99e8455c446c6259e |

## Fachlicher Befund

- `set_animation_layout` akzeptiert über `_set_behavior` nur die explizite historische Wahl keep_existing; kein produktiver Bestandsumzug in dieser Methode. #344 bereits als Fresh-Routing-Teil geschlossen. `test_animation_target_routing.py` sichert neue Ziele, alte Zuordnung und Kollisionsschutz. NativeImageAnimation bindet GIF-Befund an Manifest/Hash; unbekannte Bytes nicht als Animation raten. Weitere Formate getrennt prüfen, keine Behauptung vollständiger Formaterkennung.
- `ProtectedRelocationOwner.observe_completed_target` und `RelocationComparison._current` binden terminale Leser weiterhin an `intent.book_sha256`. `NativeMediaRetention.saved_book_version` hasht die authentifizierte Policy nach Prüfung des aktuellen Datei-Witness. `saved_book_retention` pausiert vor Commit und publiziert den neuen Stand; Gleichheit von Buchbytes ist daher kein Kontinuitätsbeleg. Der Test `test_photo_review_and_version_publication_respect_the_original_relocation_owner` (folder_then_book_save und folder_then_same_bytes_save) verlangt explizit HOLD, keine Chunks/SAVED, ursprüngliches Mapping und erhaltenen Inode.
- Historischer tatsächlich gelaufener Test 1/1 in 6,23 s (System-Python 3.13.5/GdkPixbuf) ist in #336/7253238339 dokumentiert; hier **kein neuer Testlauf**. Git-DNS blockiert, keine vollständige Checkout-/native Linux-/Windows-/Android-Abnahme. Kein Patch auf Verdacht. Die vier ausgewählten Windows-Dateien sind identisch; das belegt keine vollständige Windows-Migrationsanbindung.
- Folgepatch: authentifizierte Kontinuität eines Buchs über reguläre Saves, getrennt von revisionsgebundener aktiver Bestätigung und Restore-/Lock-Invalidierung; nur terminalen lesenden Pfad damit freigeben. Positive Matrix: identischer/geänderter Save, Restart, bekannter Originalhash ohne neuen Download. Negativ: Restore gleicher Bytes, anderes Buch, Sperre, alter/teilweiser Move, manipuliertes Mapping/Ziel/Inode, konkurrierende Aktion, verbrauchte Bestätigung; keine ungewollte Schreibberechtigung. Mit #914 abstimmen; #931 und #933 nicht parallel implementieren. #330 geschlossen mit Nachfolge #914; #926 privater Statusfix ist kein Beleg für Buchkontinuität.

## Weitere Änderungen

#932: main-Delta 636598f7a und 1621618ce betrifft ARBEITSSTAND und drei Source-Staging/Job-Dateien; #932 laut Codex korrigiert und geschlossen, #914 Paketrest. #933 neu; #931 separate Diagnose. Siehe Inventar. Keine Produktänderung, kein Merge/Release.
