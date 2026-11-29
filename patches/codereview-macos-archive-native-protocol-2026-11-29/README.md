# #785 – separater nativer Gesamtarchiv-Input-/Receipt-Vertrag (Teilpatch)

Basis main 8b319a8fa90a59f3124554b5275a3b340b1cdc62; [Bearbeitungsvermerk](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7261977355). Abhängig vom [Archivhelper 74cbacd7](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7261646047) und dessen Lesekern 4c49d503. Der klassische FileImportProtocol.Input lässt archive_payload nicht zu; seine Antwort nimmt ausschließlich result entgegen. Diese absichtliche Sperre bleibt erhalten. Zwei neue Swift-Dateien stellen separat einen Input mit dem vorhandenen 32-MiB-/Headerlimit und einen typisierten, auf 32 KiB begrenzten Receipt-Parser bereit. Bindung an Eingabebytes (SHA-256), bytegenauen Dateinamen, erwarteten Manifesthash und Format; geschlossene Schlüsselmenge, Fassung 1, Datenschema 1–3, normierter Archivhash, keine Buchdaten. Boolean und nichtganzzahlige Schemawerte werden abgewiesen; Zahlenvergleich folgt dem vorhandenen Foundation-Zahlenmodell, keine eigenständige lexikalische JSON-Zahlprüfung. Keine Ausgabe fremder Helper-Fehlertexte. Der Receipt bezeugt nur die Antwort eines vertrauenswürdigen, gebundenen Helpers; er ersetzt weder dessen Integritätsprüfung noch die spätere verlustfreie Dokument- und Restoreprüfung. Archivhash wird als validiertes Feld aus der Helperantwort übernommen, nicht erneut aus den Buchdaten berechnet. Keine Prozess-/Picker-/Renderer-/Restorefreischaltung, keine Änderung an klassischem Import.

## Tatsächlich ausgeführt

Swift 6.2.1, Linux x86_64, Swift-5-Sprachmodus, Linux-XCTest: 4/4 Testmethoden mit zahlreichen Unterfällen bestanden. Vollständiger unveränderter FileImportProtocol und OpaqueUTF8Identity, originaler Document.object-/JSONKeys-/BetaError-Ausschnitt aus Contract.swift, OpenSSL 3.5.5 als CryptoKit-SHA256-Adapter. Synthetische Helperantworten, drei erlaubte Schemata, Originalbytes und bekannter SHA-256-Vektor, fremde Quelle/Manifest/Unicode-Namen, unvollständige/mehrfache Frames, doppelte Schlüssel, Größenüberschreitungen, unzulässige Werte und sechs klassische Formatverträge in beiden Richtungen geprüft. Kein alter Archiv-API-Testlauf möglich, da die API neu ist; die bestehende Ablehnung wurde im Test der unveränderten klassischen Produktquelle tatsächlich ausgeführt. Die beiden neuen Dateien wurden per git apply --check, git apply, cmp und git apply -R auf einem leeren Testbaum vorwärts/rückwärts geprüft. Keine vollständige Projektions-/SwiftPM-/Apple-CryptoKit-/native Prozess-/Restore-Abnahme und keine echten Archive in diesem Teiltest.

Quellenbindung Gitblobs:
- FileImportProtocol.swift 7ee6892bdc01f6dd01aa4bf942d46c2437a7f1dd
- OpaqueUTF8Identity.swift 7d2a34b8062b7236c536608682e3e1e98f5c052b
- Contract.swift 13c50cc3422441d3b1e2ed8d506f45b657b2e75f; [Testauszug](ContractExcerpt.swift) 787e1a28ba8dd6bf83e6f3a153507d9efb5849b3
- Kandidat ArchiveImportProtocol.swift 3665b029f0962d20ee369fd83c72cb1edc0bb2a0; SHA-256 548d601b4ef89280e58f53e3ec4e0f6bc61ec30630b670980a03ab24dc0aeee5
- XCTest 428bcd74f8aeb34cd66a75f81668ba51bd0aa70c; SHA-256 1d4d2158579fc596991ee32c032acd936ff002394a7155d1ed5cbe6f636214c1
- [Einzelpatch](archive-native-protocol-785.patch) 13.553 Bytes, Gitblob 78cbebf2ec54553773ee44e4ff89ead304ffd8bc, SHA-256 90bcf40d70db6b78d1614e2d6800ca2f8a8285b50968af2bd2adfe32dc9f8ad0
- [XCTest-Log](results.log), [Runner](main.swift), [Linux-SHA256-Adapter](CryptoKit.swift).

## Reproduktion

Auf der genannten Basis den Einzelpatch in einem isolierten Baum anwenden. Für Linux die zwei neuen Swift-Dateien, FileImportProtocol.swift und OpaqueUTF8Identity.swift aus der Basis sowie die drei Hilfsdateien aus diesem Ordner (ContractExcerpt.swift, CryptoKit.swift, main.swift) in einen separaten Hostordner kopieren. Dort:

    swiftc -emit-module -emit-library -module-name CryptoKit CryptoKit.swift -lcrypto -o libCryptoKit.so
    swiftc -swift-version 5 -emit-module -emit-library -module-name BetaCore -enable-testing -I . -L . -lCryptoKit ArchiveImportProtocol.swift FileImportProtocol.swift ContractExcerpt.swift OpaqueUTF8Identity.swift -o libBetaCore.so
    swiftc -swift-version 5 -I . -L . -lBetaCore -lCryptoKit ArchiveImportProtocolTests.swift main.swift -o probe
    LD_LIBRARY_PATH=. ./probe

Auf macOS gehört der neue XCTest in das bestehende BetaCoreTests-Target; der Linux-Adapter ist kein Produktcode.

## Rest

Als nächstes sicherer begrenzter nativer Prozesspfad für diesen separaten Typ, mit tatsächlicher Manifestmerkmalprüfung, Speicher-Pipe ohne zusätzliche entschlüsselte Klartext-Tempdatei, Frist und Originaldateipin. Danach Picker, AEAD, ExactBook, große Archive, verlustfreie Normalisierung, lokale Einstellungen und atomarer Recovery-/Epoch-/SaveACK-Handoff. Keine Übernahme in Produkt-main, #785 bleibt teilweise offen.
