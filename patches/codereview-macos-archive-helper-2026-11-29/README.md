# #785 – separater Gesamtarchiv-Prüfbeleg im Importhelper (Teilpatch)

Basis main 8b319a8fa90a59f3124554b5275a3b340b1cdc62; abhängig vom [Lesekern 4c49d503](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7259577806). [Bearbeitungsvermerk](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7261566650).

Der bestehende vollständige helper.py weist den neuen Archivtyp an der Formatgrenze ab. Der Kandidat bietet eine separate archiv_payload-Operation ausschließlich mit explizitem Manifestmerkmal archivePayloadProtocol=1 und beiden hashgebundenen Archivmodulen. Die klassischen sechs Formatnamen, das allgemeine Framing, Eingabegrenze 32 MiB, Ausgabegrenze 96 MiB, Dateinamen-/Hash-/Manifest-/Länder-/Zeitzonenprüfung und I/O-Guard bleiben erhalten. Der Lesekern prüft die originalen Payloadbytes. Die Antwort enthält nur Fassung, Datenschema und Archivhash unter archive, keinen result-Mergeinhalt und keine Buchdaten. Der native Aufrufer muss die originalen Bytes halten und selbst die Restoregrenzen durchsetzen. Ungültige Payloads werden ohne Echo des Inhalts abgewiesen. Keine neue GUI-/Renderer-/Restorefreigabe.

## Tatsächlich ausgeführt

Python 3.13.5/Linux: 27 echte Subprozessaufrufe je Quelle mit -I -S -B, vollständiges helper.py, minimaler kontrollierter Manifest-/Bundleaufbau, echte unveränderte archive_payload.py und Desktopfunktionsausschnitte aus 4c49d503. Original 11/27; Kandidat 27/27. Zwei synthetische gültige Archive (Linux-/Windows-Label, nicht zwei unterschiedliche Kanonisierungsalgorithmen), negative Schema-/Hash-/Token-/ExactBook-/UTF8-/Duplikat-/Manifest-/Framing-/Regionsfälle, sechs klassische Dispatchwege mit Doubles. Die Probe prüft die tatsächlich gebundenen Antworten und dass kein Archivinhalt/klassisches result zurückgegeben wird. Die bisherige Windows-Ordinal-Kanonisierungsprüfung stammt separat aus 4c49d503, nicht aus diesem Lauf. Keine vollständige Projektions-/AST-/Manifestbau-, klassische Produktparser-, 32-MiB-Stress- oder native Mac-Prozessprüfung.

Quellenbindung: Original helper.py b2b0cd8e3dbddcf1823522c83e9c410a8276fb75; geprüfter Kandidat 32756d832c4f316dda049cb4b061d06f23343a42, SHA-256 e378703b279299cffa81a7bf8b9b8fae250c7feefc625df1f9f05dbb159a54c9. Generatorbasis 5580f47dc99b0d669a384ce1eed0455b49611862; nur Manifestfeld ergänzt. Payload f4111deb77a7f070fc4452767ea25706855a97c6, Desktopauszüge 8bab4b6655ae06bdd0358ba778b3e7f3ce3c3bec. Probe 26b5141a3d5888fb6eba04d00d4658b4c39c3596, SHA-256 1fcb0148a876c4a7c956e6111a53db02aeadfc85c37f49c534fe18e6a899dc71. [Ergebnis](after.log).

## Wiederholung

In separatem Hostordner probe.py und die beiden vorstehenden unveränderten Dateien archive_payload.py und desktop_archive.py aus dem [Artefaktordner 4c49d503](https://github.com/maik3531/Magnolie-Organizer/tree/4c49d503b80244aa3c95fe169b37183def2a66d7/patches/codereview-macos-archive-payload-2026-11-29) ablegen. Original helper.py als before.py, den mit diesem Patch geänderten helper.py daneben ablegen. Python probe.py before before.py (erwartetes Rot 11/27), Python probe.py after helper.py (27/27). Die Testmanifest-Dateien und klassischen Parserdoubles werden in temporären Verzeichnissen erzeugt. Vor Produktbau zunächst den Lesekern 4c49d503 und diesen Nachtrag anwenden (Generator-Quellenliste und Manifestmerkmal zusammen). Kein Produkt-main-Merge.

## Rest

Separates natives Input-/Receipt-Parsing (kein klassisches FileImportProtocol.formats-Opt-in), sichere Speicher-Pipe ohne neu eingeführte Klartext-Tempdatei für entschlüsselte Archive, Frist, Byte-Pin und Auswahl, AEAD aus 93f221b1, ExactBook, große Archive, Normalisierung, lokale Einstellungen und atomarer Recovery-/Epoch-/SaveACK-Handoff. Keine Freischaltung. #785 noch nicht vollständig geliefert.
