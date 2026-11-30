# #785 – ExactBook-Helper und typgebundener nativer Prüfbeleg (Teilpatch)

Basis main `8b319a8fa90a59f3124554b5275a3b340b1cdc62`; [Bearbeitungsvermerk](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7268060707). Abhängigkeiten in Reihenfolge: Lesekern 4c49d503, Helper 74cbacd7, Native-Protocol aabcf7af, Pipe 84819a3d, ExactBook-Leser 58ea24c0. Die Produktdateien sind nicht auf main übernommen. Dieser Patch setzt die vorherigen Einzelpatches voraus.

## Änderung

Der bisherige Helper weist den ExactBook-Auftrag bereits am Format-Gate ab. Der neue native Auftrag `archive_exact_book` ist ausdrücklich getrennt von `archive_payload` und den sechs klassischen Formaten. Nur bei beiden typisierten v1-Manifestmerkmalen und allen drei hashgebundenen Lesermodulen wird der ExactBook-Reader aufgerufen. Der Projektionsgenerator bindet die neue Datei in Original- und Ausgabemanifest ein. Beide Reader bleiben unverändert; keine Ausweichroute zwischen Hashdomänen. Der Helper gibt nur den typisierten Beleg mit Original-Payloadhash, Manifesthash, Dateiname, Archivhash und Schema zurück, keine Buchdaten, keinen Mergeinhalt. Fehler aus dem Reader werden ohne private Daten ausgegeben. Swift Input und Receipt tragen ein geschlossenes Kind; Default bleibt ordinary, das Antwortformat muss exakt der Anfrage entsprechen. Der native Prozess nutzt den entsprechend typisierten Manifest-Preflight. NSNumber-Preflight prüft numerische Eins und nicht Boolean, keine eigenständige lexikalische Ganzzahlprüfung; Python verlangt zusätzlich tatsächlichen int. Auswahl/AEAD-Host bleibt noch auf ordinary, keine Restorefreigabe oder UI-Änderung.

## Ausgeführte Tests

- Python 3.13.5/Linux: 28 tatsächliche Subprozesse je Fassung mit -I -S -B, vollständig rekonstruiertem und Gitblob-genau gebundenem Helper. Vorher 15/28, nachher 28/28; vor dem Patch fehlen insbesondere alle positiven ExactBook-Aufträge, Fehlerrouten enden schon am Format-Gate. Echte unveränderte Readerblobs 808f3db83f37568dc28a051740811e27929df210 (ExactBook), f4111deb77a7f070fc4452767ea25706855a97c6 (ordinary), 8bab4b6655ae06bdd0358ba778b3e7f3ce3c3bec (Desktopauszug). Synthetischer unabhängig formulierter Windows-Hashvektor mit Plus-Zeichen und Exponent, Schemata 1–3, Domänentrennung, Manipulation, Manifest-, Format-, Quellhash- und Regionsfehler. Klassische sechs Dispatchwege mit kontrollierten Parserdoubles; kein neuer vollständiger klassischer Importnachweis. [Vorher](before.log) · [Nachher](after.log).
- Swift 6.2.1/Linux Swift-5-Sprachmodus, OpenSSL 3.5.5 für SHA-256: 20/20 kontrollierte Prüfungen der vollständigen neuen ArchiveImportProtocol-Quelle, synthetische Antworten, bidirektionale Formatverwechslung, fremde Source-/Manifesthashes, Capability-Gegenproben. FileImportProtocol-Konstanten und Hash sowie Document.object/BetaError sind Hostadapter; keine neue Prüfung des echten Duplicate-Key-Scanners oder der klassischen Swift-Importklasse. [Log](swift.log).
- Die beiden tatsächlich getesteten Dateien lokal mit git apply --check, git apply, cmp, git apply -R --check und git apply -R geprüft, ursprünglicher Baum wiederhergestellt. Alle vier Patchdateien in der GitHub-Quellenrekonstruktion vorwärts/rückwärts kontextgenau geprüft; Helper-/Swift-Vorher-/Nachherblobs entsprechen den lokal getesteten Dateien. Generator und MacBeta-Prozess hier nur Text-/Vertragsprüfung, kein vollständiger Projektionsbau, keine native Prozess-/Apple-SDK-/SwiftPM-/Pickerprüfung.

## Quellenbindung

- [Patch](archive-exact-receipt-785.patch), Gitblob 4471a22dbfab6387d76d155647b6ebe21b27948b.
- Helper vorher 32756d832c4f316dda049cb4b061d06f23343a42; [nachher](after.py) 36b4be50c1b7135b455ef4785a769d92a459895f, SHA-256 8b679dd5098e6537d15239f32c277e1e74d98bf05b17b75a3dde4d4286e33450.
- Swift vorher 3665b029f0962d20ee369fd83c72cb1edc0bb2a0; [nachher](ArchiveImportProtocol.swift) ee19e1692e69b2663f804f18aaf697be11f86f23, SHA-256 90fd866be2b924d710bad26b293e57639fc2ac5ea5d2fc8c73b9d4263489db29.
- Generator vor/nach 28ae371920daa402a277b76f5b539bff7f3f0647 / febfd86afa678af1f6685bf463be926d56371118; Prozess vor/nach b9481881529cb7f0ab6aadb17ec1e53a408e3125 / 21b7cecd5a85e8bd08d6f6c8ede2660c8d0b00f0.
- [Python-Probe](probe.py) da2a822935e70f2ba288a505b10155e153a68bb0, SHA-256 3261e3ff543b9ea1484378287453cd1b3fbebc4c39f10d0089bb945828f18124; [Swift-Probe](main.swift) d187ba5f27897d64b3a491cb30ea250844559abd, [Adapter](Adapter.swift) 0eb98760bd27affbc1b12b8b4659035e99f9155d.

## Wiederholung

Die drei Readerdateien aus den genannten Vorgängerartefakten neben probe.py ablegen (archive_exact_book.py aus 58ea24c0, archive_payload.py und desktop_archive.py aus 4c49d503). Im Hostordner:

    python probe.py before.py
    python probe.py after.py
    swiftc -swift-version 5 ArchiveImportProtocol.swift Adapter.swift main.swift -lcrypto -o swiftprobe
    ./swiftprobe

Der erste Befehl endet absichtlich mit 15/28 und Status 1. Die Hostadapter und Testdaten gehören nicht in das Produkt. Vollständiger Projektionsbau auf dem zusammengeführten Reviewkandidaten und echte Windows-Writer-Fixtures bleiben erforderlich.

## Rest

Explizite Typwahl ausschließlich anhand der gehaltenen validierten Payload, typgebundener Check im Auswahlhost, verlustfreie ExactBook-Repräsentierbarkeit und tatsächliche native Buchhash-/Restore-Semantik; kein Beleg einer Restore-Autorität durch den Receipt allein. Danach lokale Quellenautorität, Größenlimit, Recovery-/Epoch-/SaveACK-Handoff und Dispatch/UI/Übersetzungen. Keine Mac-Nativabnahme, kein Windows-Writerlauf, keine Pakete; #785 noch Teilumfang.
