# Review 14.12.2026 – #302 und Tablet-Kontaktpfade

Basis: main `551e5f64c35245d341fbef74cc0d1a7e71abe2c5`, Linux/Windows/KDE/Handbuch v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`, Notes 1.0.22 in v2.0.31 `3d3a968241b0abc693689f03de3ac16aecbdbd8a`, Notes-Tag `0a3a981a7b9461c09794a171e6f2c204a41f0a6c`. 17 Releases und drei maßgebliche Tags erneut gelesen. Mac/Tablet 1.0.1 Beta. Kein neuer unabhängiger Store-/F-Droid-Kanalnachweis.

## #302 – lesender Quellabgleich

Aktueller lesender Abgleich: 8 vollständige Release/main-Dateipaare, 4 blobidentisch, 7 Python-Methoden textgleich. Privater Writer-Entry, Daemon-Prepare und Windows-Writer vorhanden, produktive durchgehende Übergabe nicht nachgewiesen; bestehender Worker-Test ruft private Schritte selbst auf. Kein neuer Laufzeittest/Patch.

Datei (Release → main Blob):

- magnolie-organizer/bin/magnolie-organizer: d7ba4fe35bd69e484597151c8bbd1ad126caccba → 575364cedc72417733be188fc8c87e281caaacfd
- magnolie-organizer/bin/magnolie_hintergrund.py: e8aaba4bc3f0446c3e6b3a0e31c7426eb1396ed2 → 7cc2f228c193e953aecb87762612a6d387381307
- magnolie-organizer/bin/magnolie_telefon.py: 3244071f38b68e7f9c540e31678e48c9e8f8c187 → 77bc84ad2335a29088bda9304857d163a67d2e13
- magnolie-organizer/bin/magnolie_personal_actor_writer.py: fcf7b0a53a6dd091be85eca2e498513dd82e2c05 (identisch)
- Windows BridgeDispatcher.cs: 90176f1c06d53db5d32e7c4a90b02f84ed1bef22 → 8a1517b03b9df34d8eb8852184881b082e71b935
- Windows TelefonCoordinator.Actor.cs: 493cc1088d737a0115493049f68a63b68e96b80e (identisch)
- Windows NativeHistoricalWriterInvocation.cs: 66447d27a2aab43ddf93197f07d61738cfa9d92d (identisch)
- magnolie-organizer/pruefungen/test_personal_actor_historical_file_writer.py: a8a2ae1844e954c351c5e193bd060e84218533b1 (identisch)

GUI _telefon_actor_historisch_speichern nur Definition im vollständigen GUI-Quelltext, ausdrücklich kein öffentlicher/IPC-Entry; lokaler Service/Registry erforderlich, Daemon braucht Broker-Handoff. Daemon _phone_actor_historical_prepare_operation und Proxy prepare_personal_actor_historical_restore_save liefern Prepare mit data_closed:true, book_persisted:false, phone_persisted:false. Service Prepare/Check/Write/Confirm jeweils textgleich. Windows BridgeDispatcher hat private Prepare-Methode und historischen SaveAsync-Zweig, keinen Aufrufer der Prepare-Methode und keinen Confirm-Handoff in dieser vollständigen Datei. Worker-Test ruft GUI-Entry und anschließend Service-Confirm selbst auf. Kein globaler Aufrufgraph, keine neue native oder Host-Laufzeitprüfung. Früherer Cleanup-Nachweis (140/140) bleibt separat. Nächster Schritt wie im [Fachissue](https://github.com/maik3531/Magnolie-Organizer/issues/302#issuecomment-7689223545); kein neuer Patch, keine aktive eigene Reservierung.

## Tablet – drei funktionale Befunde, in Codex-Bearbeitung

- [#1215](https://github.com/maik3531/Magnolie-Organizer/issues/1215#issuecomment-7688753807): Lokale Kontaktlöschung erreicht Papierkorb nicht; fehlender pre-contact-delete-Checkpoint. Codex meldet private Korrektur 2a3863e8ba4b9ea11f76eb1d2155544310b384ac, 250 Web-/24 Vault-JVM-Tests; native contact-trash-Suite 62fd7cb0 vorbereitet, 77 Runner-Hostfälle und Instrumentierung kompiliert, nicht nativ ausgeführt. Native contact-trash-Suite auf autorisiertem gebundenem Tablet-Kandidaten; Integration und reale Wiederöffnung, ohne zweite Implementierung.
- [#1216](https://github.com/maik3531/Magnolie-Organizer/issues/1216#issuecomment-7689098366): Bestätigter Kontaktmerge scheitert an fehlendem pre-contact-merge-Checkpoint. Codex meldet private Korrektur 58e0cf7087a7a10e5490ee36f17baa349b2d956b, 254 Web-/24 Vault-JVM-Tests; contact-merge-Suite fb4f9320 vorbereitet, 77 Runner-Hostfälle, kein nativer Lauf. Native contact-merge-Suite, Persistenz/Reopen und Paketbindung abnehmen; Codex-Umfang nicht doppeln.
- [#1217](https://github.com/maik3531/Magnolie-Organizer/issues/1217#issuecomment-7689250211): Direkte Kontaktfoto-Variantenwahl scheitert am fehlenden pre-contact-Checkpoint. Codex meldet private Korrektur 305034fd2ac845c8d13fbfa2516e1895a0bc1d93, 258 Web-/24 Vault-JVM-Tests einschließlich dreier getrennter Kontakt-Checkpoints; kein nativer Nachweis. Native Foto-/Dateiauswahl und Save/Reopen auf autorisiertem Kandidaten prüfen; Codex-Umfang nicht doppeln.

Öffentlicher Tablet-Adapter tablet.js Release d7d072dff75fd1336e3b2b3c16230281453e877b / main 291bc152a4ab10d90b61701ed3e792e54c5b1fb1, MainActivity.kt a5613f8843ec8bd6f897471722ec01b86a74cb41 / aedf071b0f1742b9c9d063d0aae90cfe861324a7: kein mutations_snapshot-/pre-contact-delete-/pre-contact-merge-Pfad, unbekannte Commands werden abgewiesen. Vault.kt 910c2cffb885748d448b69a2753ce3c9c49e2b46 / f5bac7f8e642551dd08dc800cc2dafbd24d9161b: vorhandene atomare Speicherhooks sind kein Beleg für den Kontaktcheckpoint. Lesende Bestätigung, keine unabhängige GUI-Reproduktion. Private Suite-Commits #1215/#1216 bei Zugriff HTTP 422; Codex-Tests nicht wiederholt. #465 meldet drei getrennte Altstände, 32 JVM/257 Web/77 Runner, Instrumentierungen kompiliert; native Läufe offen. #276 trennt lokalen Papierkorb von Telefon-Providerrechten. #1213/#1214 Portnachträge gelesen, kein physischer Nachweis.

## Bestand und Grenzen

130 Fachissues, 14 PRs, 144 eindeutige REST-Objekte; fachliche Einzelprüfung nicht abgeschlossen. Neu: 1217, 1216, 1215. Metadatenänderungen: 302, 465, 1213, 276, 1214, 923. Lokaler Git-Zugriff: DNS-Fehler github.com. GitHub-API verfügbar; keine Vollprüfung, kein neuer ausführbarer Patch, keine Issue-Schließung, kein Produkt-main-Merge, Release oder neue Automation. Abschlussbedingung nicht erfüllt.
