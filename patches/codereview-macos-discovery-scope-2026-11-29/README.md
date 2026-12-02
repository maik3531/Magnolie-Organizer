# #785 – ausgewählte lokale Mac-Quelle fehlersicher erkennen

Basis main: `8b319a8fa90a59f3124554b5275a3b340b1cdc62`. Eigenständiger Teilpatch, keine Produktübernahme. Zuständig: ChatGPT-Code-Monitoring, 29.11.2026, [Bearbeitungsvermerk](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7259049795).

## Reproduktion und Lösung

Die Menüfunktion `listSystemSources` fordert ausdrücklich die Rechte für den gewählten Apple-Dienst an, liest danach jedoch den dienstübergreifenden Status. Dieser fängt einen Fehler beim Lesen der Adressbücher ab und liefert eine leere Liste plus globalen Fehlertext; das Menü ignoriert den Fehlertext. Im kontrollierten Test erscheint dadurch dieselbe leere Liste wie bei einer erfolgreichen leeren Abfrage. Außerdem werden unnötig weitere bereits autorisierte Dienste gelesen. Ein zwischen ausdrücklicher Freigabe und Abfrage oder während der Abfrage simulierter Rechteverlust kann ebenfalls als leere oder veraltete Namensliste erscheinen.

Der Patch führt eine auf genau den angeforderten Dienst begrenzte Leseoperation in der bestehenden seriellen SystemAccounts-Fassade ein. Vor und nach dem nativen Lesen werden Zugriff und Leseabbruch geprüft. Lesefehler bei Contacts erhalten die bereits bestehende generische Fehleraussage; erfolgreich leere Listen bleiben leer. Sortierung und Namensbildung (inklusive Kalenderkonto) bleiben gleich. Die gemeinsame Statusschnittstelle, Synchronisation, Import- und Schreibfreigaben, Providerdaten, native Zugriffseinholung und alle Dokument-Guards bleiben unverändert. Kein neuer Dialog. Die vorhandene EventKit-API für Kalenderlisten ist nicht werfend; nicht beobachtbare native Fehler werden hier nicht erfunden.

[Einzelpatch](discovery-scope-785.patch). Drei exakte Text-Hunks auf den vollständigen entfernten Quelldateien vorwärts und rückwärts geprüft. Auch nach vorheriger Anwendung des separat gelieferten [Lebenszykluspatches](https://github.com/maik3531/Magnolie-Organizer/blob/c114c823313bd6e7a7e9b83be729bfb73be267cd/patches/codereview-macos-discovery-2026-11-29/discovery-785.patch) vorwärts/rückwärts geprüft. Wenn beide eingepflegt werden, zuerst den Lebenszykluspatch, dann diesen Patch anwenden; nicht beide über bereits integrierte Änderungen hinweg anwenden.

## Tatsächlich ausgeführte Prüfung

Swift 6.2.1 unter Linux, Swift-5-Modus, `swiftc` und ausgeführte Binärdatei. Aus der Originalquelle entnommener Statuskörper, alte Menü-Listenauswahl und neue Store-Methode mit kontrollierten EventKit-/Contacts-/Rechte-/Abbruch-Doubles. Die neue asynchrone Fassade und der Menüaufruf wurden zusätzlich quellengebunden auf den erwarteten Aufruf geprüft, nicht als native asynchrone Methode ausgeführt. Der alte perform-Vor-/Nach-Abbruchcheck ist im Hostmodell berücksichtigt. Ausführung anhand lokal geprüfter Ausschnitte; alle fünf relevanten Original-/Kandidatenausschnitte danach per Gitblob-Abgleich mit den vollständigen entfernten Dateien bzw. dem darauf angewendeten Patch identisch nachgewiesen.

- Original: 11/21 bestanden, 10 fehlgeschlagen ([Ergebnisse](before.json)).
- Kandidat: 21/21 bestanden ([Ergebnisse](after.json)).
- Gegenproben: Lesefehler vs. echte leere Listen, unnötige Fremddienstabfragen, Rechteverlust je Dienst vor/während Lesen, Abbruch vor/während Lesen; Namensbildung/Sortierung und normale Quellen unverändert.

Wiederholung mit einem vollständigen Checkout der genannten Basis: `python3 probe.py /pfad/zur/basis`; danach Patch in eine getrennte Kopie anwenden und `python3 probe.py /pfad/zum/kandidaten --candidate`. [Prüfer](probe.py).

## Prüfsummen und Grenzen

- Original SystemAccounts.swift Gitblob `a92d6d127e064a2ed09b09c3fa1b7cf809bee9dd`; main.swift `d3f4895bd3a4696079de1c11a8d70d9b43009918`.
- Original Store-Status `47928cdaaa87edeb4046b143ec5f25812a6162c5`, Statusfassade `a169f8e9726d5add3321df9c6a3c4e46e74e8e6e`, Menüauswahl `fd84f35458d5cafa4a5b110f91466471c3b034e9`; neue Store-Methode `e6999f228fac1bbf18e044032cedda63e45ff768`, neue Fassade `83dad2db6f9e727654d9b95a875195e19aaf27a5`. Gitblob-Hashes lokal und am entfernten Ausgangs-/Kandidatenquelltext identisch.
- Patch Gitblob `b26954d7c57605baa5f7adcd72a04d4dcbf7d63b`.
- Prüfer SHA-256 `5a97c5d69b5df4b8e8e6438653389919096bf8912cece513de3e9023c65a79fb`; Originalergebnis `6919986df87a76fc22b08fc2c58aa4c2e467fecb0b5b9f957f832afdcfc8f935`; Kandidatenergebnis `ac9ac8a413a65bf624f0bcb916ddd98ade28724b41cb22a6e7bc835c4178f72d`.

Kein AppKit-/TCC-/EventKit-/Contacts-Live-Test, kein vollständiger Mac-App-Bau und keine native Rechtewechsel-/Thread-Abnahme. Linux/Windows verwenden andere Provider; dieser Patch ist Mac-spezifisch. Die früheren Lebenszyklusgrenzen bleiben gesondert. Das Gesamtarchiv samt Kennwort-/Integritäts-/Recovery-Vertrag bleibt Implementierungsrest in #785. Keine neuen Issues, keine Änderung an main, keine Pakete.
