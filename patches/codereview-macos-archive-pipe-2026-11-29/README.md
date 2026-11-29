# #785 – begrenzter nativer Gesamtarchiv-Pipe-Transport (Teilpatch)

Basis main 8b319a8fa90a59f3124554b5275a3b340b1cdc62, unverändert unmittelbar vor Veröffentlichung. [Bearbeitungsvermerk](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7262737442). Abhängigkeiten: Lesekern 4c49d503, Helper 74cbacd7, Input/Receipt aabcf7af. Die bestehende klassische FileImportProcess.run-Methode schreibt ihre Eingabe in einen sofort entlinkten temporären Dateideskriptor; das ist nicht der gewünschte ausschließlich speicherbasierte Pfad für entschlüsselte Gesamtarchive. Der Archivtyp besitzt dort bisher keinen Anschluss. Der neue separate runArchive-Aufruf verlangt das Archivmanifestmerkmal (Zahl 1, kein Bool/String), nutzt dieselben festen Bundlepfade und bindet den Receipt an den Hash der gelesenen Manifestbytes. Der unabhängige Archivtransport nutzt drei Pipes, nichtblockierende Lese-/Schreibdeskriptoren und eine monotone Frist für den gesamten I/O-Austausch einschließlich blockiertem stdin. Die Eingabe bleibt auf 32 MiB und 8192 Headerbytes begrenzt, stdout auf 32 KiB, stderr auf 64 KiB; Diagnostik wird nicht als Nutzerausgabe übernommen. Vorzeitiges Ende oder Nichtnull-Exit ist kein erfolgreicher Receipt. SIGPIPE wird auf dem Workerthread behandelt, die ursprüngliche Maske wiederhergestellt; keine globale Signaländerung. Fehlerpfad schließt die Eingabe und beendet den direkt gestarteten Prozess mit begrenzter TERM/KILL-Nachfrist. Keine Shell, keine neue entschlüsselte Klartextdatei, kein Rendererpfad, keine Restorefreigabe, kein Eingriff in klassische Importe.

## Ausgeführte Prüfungen

Swift 6.2.1, Linux x86_64, Swift-5-Modus, Python 3.13.5. Vollständiger neuer Pipe-Quelltext und minimale BetaError-Testdefinition, echte Foundation.Process/POSIX-Pipes mit synthetischen Python-Subprozessen: **9/9 Fälle**. 2 MiB bytegenauer Eingang, gleichzeitige Ausgabeströme vor Eingabe, 32-KiB-Grenze, stdout-/stderr-Flut, frühes Ende ohne Eingang, Nichtnull-Exit, 0,4-s-Frist bei blockiertem Eingang mit ignoriertem TERM und blockiertem Ausgang. Negativfälle prüfen die konkrete Fehlerklasse und die Fristfälle die verstrichene Zeit; keine erfolgreiche Testpunktzahl für die bisher fehlende Archiv-API erfunden.

Zusätzlicher kontrollierter Host für die tatsächliche neue runArchive-Methode und unveränderte fixedFile-Methode mit temporärem synthetischem Bundle und kopierter Host-Python-Laufzeit: **6/6 Fälle** (Merkmal 1, fehlend, Bool, 2, String, übergroßes Manifest). Document.object, Digest und Receipt-Vertrag sind hierbei ausdrücklich Doubles; keine kryptografische oder echte Archivhelfer-Ende-zu-Ende-Abnahme. Der bereits gelieferte separate Receipt-Parser ist nicht erneut ausgeführt worden. Die Methode und die unveränderte fixedFile-Methode im Testauszug stimmen mit dem Patch bzw. Original überein. Text-Hunks anhand der vollständigen entfernten Datei und des neuen Quelltexts vorwärts/rückwärts rekonstruiert; exakt gleiche Original-/Kandidatenbytes. Kein vollständiger SwiftPM-Bau, keine Apple-Darwin-/AppKit-/native Mac-Abnahme. Nicht geprüft: Foundation.Process-Startzeit außerhalb des I/O-Loops, maximaler 32-MiB-Stress, Apple-Signal-/Prozess-/Pipe-Verhalten, Nachkommen eines vertrauenswürdigen Helpers, systemweite Löschung aus Swap/Crashdump (keine solche Garantie), echte Picker-/Originaldatei-/AEAD-/Restoreintegration. Begrenzte Nachfrist ist kein Nachweis für atomare Prozessreinigung aller möglichen Nachkommen.

## Quellenbindung und Reproduktion

- Unveränderte FileImportProcess.swift: Gitblob cb487878dc5dd2ace76f0a162bdab1ac263bd373; Kandidat b9481881529cb7f0ab6aadb17ec1e53a408e3125.
- [Einzelpatch](archive-pipe-785.patch): Gitblob 136b8d6c444c73e1dd40e9e08e6857beafd58dde (9951 ASCII-Bytes).
- [ArchiveImportPipe.swift](ArchiveImportPipe.swift): edff23a46ebe96a66de61800342888912b6c3fad, SHA-256 fd3463ab168f63318e897e0e6e71d4018ad27d137d6e1cd4f6967ffe5ab333d1.
- [probe.swift](probe.swift): dea0f8894856e868d34133a3b6ab94bf35382c37, SHA-256 aa6a670ef5de1b23cd0c09de1d7a9b2aa323b3b927d2d1350d7719c9836dff99; [results.log](results.log): 591134ba2d7d6abdcdaeccd6bee54ac60c9e1fb7.
- [wrapper.swift](wrapper.swift): 59dfc6dbef1634ac1e4e107647bda1543c5eef17 (extrahierte Methode mit Original-fixedFile, Linux-Imports); [wrapperProbe.swift](wrapperProbe.swift): 492f934ed5bccbf2ff5e18b556be42cdeff7b774; [wrapper-results.log](wrapper-results.log): ccc376c040473f4703d7d736805af5744a8be2c8.

Im isolierten Host-Verzeichnis:

    swiftc -swift-version 5 ArchiveImportPipe.swift probe.swift -o probe
    ./probe /usr/bin/python3
    swiftc -swift-version 5 ArchiveImportPipe.swift wrapper.swift wrapperProbe.swift -o wrapperProbe
    ./wrapperProbe

## Nächster Schritt

Frisch auf konkurrierende Codex-Aktivität und Übernahmen prüfen. Native Picker- und Originaldateibindung, getrennte AEAD-Öffnung (93f221b1), geprüfter Archivreceipt und anschließende verlustfreie Document-/Recovery-/SaveACK-Integration verbinden; ExactBook, größere Archive und lokale Einstellungen bleiben gesonderte Implementierungsreste. Keine Produkt-main-Übernahme und keine Pakete. #785 nicht vollständig geliefert.
