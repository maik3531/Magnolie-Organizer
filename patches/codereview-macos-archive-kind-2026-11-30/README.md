# #785 – Typwahl aus gehaltenem Klartext-Payload (Teilpatch)

Basis main `8b319a8fa90a59f3124554b5275a3b340b1cdc62`. [Bearbeitungsvermerk](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7268658388). Abhängig von 42c00e1f (Selection/Host), bc06d53b (typgebundener Helper/Protocol) und deren dokumentierten Vorgängern; nicht allein auf Produkt-main anwenden.

## Befund und Änderung

Im zusammengesetzten bisherigen Selection-Pfad wird jedes Payload als ordinary übergeben; der Receipt-Check auf dieser Ebene prüft nur den Sourcehash. Der neue Typentscheid erfolgt ausschließlich auf den tatsächlich gehaltenen Klartextbytes, nach ggf. AEAD-Öffnung, mit dem vorhandenen strikten Document.object und vor Helperdispatch. Fehlender Marker oder echtes JSON-false bleibt ordinary; ausschließlich echtes JSON-true mit Windows-Plattform ist ExactBook. Numerische, String-, Null-, Objekt- und Arraymarker sowie ungültige Payloads werden vor dem Helper abgewiesen. Kein Typ aus Dateiname, äußerem Verschlüsselungsumschlag, Einstellungen oder versuchsweisem Hashfallback. Unveränderte Payloadbytes und getrennte Originalhashes bleiben erhalten; der zurückgegebene Receipt muss zusätzlich denselben Kind besitzen. Kein Restore, keine UI-Freischaltung oder neue Autorität. Die erneute strikte Prüfung des gehaltenen Klartexts verursacht zusätzlichen Parseaufwand; große Archive und Speicher-/Zeitgrenzen bleiben gesondert zu prüfen.

## Tatsächlich ausgeführt

Swift 6.2.1/Linux x86_64, Swift-5-Modus: identische 22 kontrollierte Fälle auf bisheriger und gepatchter Selection-Quelle, vorher 7/22, nachher 22/22. Tatsächliche temporäre Dateien, echtes SHA-256 (sha256sum), vollständiger typgebundener Protocol und originaler Document.object-/JSONKeys-/BetaError-Auszug, OpaqueUTF8Identity. AEAD und Helperantwort sind kontrollierte Doubles, der Protocol-Responseparser ist echt. Positiv: ordinary ohne/mit false, ExactBook true, verschlüsselte Typwahl in beide Richtungen, verschachtelter Marker. Negativ: sieben ungültige Markertypen, ExactBook/Linux, escaped Duplikat nach Entschlüsselung, falscher Payloadmarker, UTF-8, Größenlimit, gleicher Hash mit falschem Kind in beiden Richtungen, Helferfehler ohne Ausweichroute, atomarer Dateiaustausch. Einige synthetische Payloads enthalten absichtlich nur Typmerkmale, keine vollständigen gültigen Archivmetadaten. Kein neuer echter AEAD-/Python-Helper-/Windows-Writer-/Mac-SDK-/Picker-/Restore-Ende-zu-Ende-Lauf. Die bisherige Helper-Validierung bleibt erforderlich. Lokales git apply --check/apply/cmp und rückwärts --check/apply/cmp bestanden.

## Quellenbindung

- [Einzelpatch](archive-kind-785.patch) Gitblob b0f659567eeb18b5e4cb64703c5aa6c853376c3d, SHA-256 bdeeb695b4a66f43572be8fad6bbb63a085a03d4a9000ae149e6b02332b5d2c8.
- Selection vorher 33e0436b05fccca8a3ea4cbc1b61d11a74c40889, [nachher](ArchiveImportSelection.swift) ec34eaf922a6e58e9734eb1770b2871edecbc027, SHA-256 1b92b8411dd5c2d1e1a1ba1d53182c66f450763aa6e43d6fd0fc75e17f7524cf.
- [Probe](probe.swift) 474dbb0134dd0e99a9e3bd3eb7a3377eb96f0859, SHA-256 d5b8f4a0cda0b88445fd5fefc2aa60387828b88588754ed766236a657d0737df.
- [Vorher](before.log) fb465a9460279f1c9a8c7b788da8462a98e6223c, [nachher](after.log) d853de5ce96480f6f4b77f64d3d833ca1626e185.
- Unveränderte, lokal Gitblob-genau rekonstruierte Abhängigkeiten: ArchiveImportProtocol.swift aus bc06d53b ee19e1692e69b2663f804f18aaf697be11f86f23, ContractExcerpt.swift aus aabcf7af 787e1a28ba8dd6bf83e6f3a153507d9efb5849b3, OpaqueUTF8Identity.swift aus main 7d2a34b8062b7236c536608682e3e1e98f5c052b.

Reproduktion: die drei Abhängigkeiten neben probe.swift und die jeweilige Selection-Fassung legen, dann
```
swiftc -swift-version 5 ArchiveImportSelection.swift ArchiveImportProtocol.swift ContractExcerpt.swift OpaqueUTF8Identity.swift probe.swift -o probe
./probe
```
Vorherfassung endet erwartungsgemäß mit Status 1; nachher Status 0. Die Hostadapter gehören nicht in das Produkt.

## Rest

Verlustfreie ExactBook-Repräsentierbarkeit und native Buchhash-/Restore-Semantik, lokale Quellenautorität, Größen-/Speichergrenze, Recovery-/Epoch-/SaveACK-Handoff und Dispatcher/UI/Übersetzungen. Keine Produkt-main-Übernahme, kein neues Issue, kein Release. #860 bleibt für den erweiterten Kalenderauftrag reserviert und offen.
