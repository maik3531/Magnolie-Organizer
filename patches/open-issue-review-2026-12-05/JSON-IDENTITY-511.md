# #511 – Unicode-JSON-Schlüssel: Aktualitätsabgleich 06.12.2026

Basis: [main ae9d8123](https://github.com/maik3531/Magnolie-Organizer/commit/ae9d8123967ad2643b274294e0db1874d884b53d), [v2.0.34 a70e3f2e](https://github.com/maik3531/Magnolie-Organizer/commit/a70e3f2ee2cdaf3480757d9c871b3ac7f060820b) (Mac 1.0.1). [Fachissue](https://github.com/maik3531/Magnolie-Organizer/issues/511#issuecomment-7448927170); #455 geschlossen, betrifft primär opaque Kalender-/DAV-Identitäten; #511 ist der ausdrücklich getrennte JSON-Buchrest. Historischer Schutzteilpatch [55a31270](https://github.com/maik3531/Magnolie-Organizer/blob/cf7b3f2bf4e8afee662a4926f32fc989d7ff7df8/contracts/macos-issue-publication-2026-11-26/patches/55a312701a259c9c91d11d3dfb95efdd9a73f0eb.patch) gelesen (Blob c415be4c2e659e3bd1ab8451b2a5ec8c28182b14). Alle sieben betroffenen Dateien sind vorhanden. Vier (Dokumentation, i18n, Swift-Test, JS-Test) sind auf allen drei Pins (historische Lieferung, Tag, main) exakt gleich; Contract, Runner und test_host.py wurden weiterentwickelt. Die vollständige Hosttestmethode test_opaque_json_keys_reach_the_native_boundary_unchanged ist auf allen drei Pins textidentisch. test_host.py-Blobs: historisch 9dd58d977f40ff259c0b398c97197fbd774b689d, Tag a1e3bc2a2e29511f95aedf9e5eb8ab5f934ce2c1, main e751ad62255c4b1814b965410690bcb2eef1b4d2. Die korrigierten Contract-Hunks (opaque byKey/byID, zwei Schlüsselsets, explizite Diagnose vor JSONSerialization) sind erhalten. Kein erneutes Einspielen.

## Quellbindung
Alle folgenden Blobs sind auf Release und main identisch, Pfade unter Magnolie-Organizer-macOS-Beta/:
- Sources/BetaCore/Contract.swift: 13c50cc3422441d3b1e2ed8d506f45b657b2e75f
- Sources/BetaCore/OpaqueUTF8Identity.swift: 7d2a34b8062b7236c536608682e3e1e98f5c052b
- Tests/BetaCoreTests/DocumentOpaqueIdentityTests.swift: 4ba1a108f6db7caf7d90d37059dd85a03bd74fe5
- JSON-IDENTITY-511.md: cf023389ede8ea311b60be403e7cf084e51572ad
- tests/opaque_json_keys.mjs: 420e22d4c90762199a6c07f80dee7bb31fe31dda
- tools/check_opaque_json.py: 304d87665a5a78bb25d7739b4d539ef42fa52e96
- Resources/native-extra-i18n.json: 78cbb8a1617780d79b611064e573424c1e2abbfe
- Sources/BetaCore/AtomicStore.swift: 62585fed6efe24b306de224188c2cb855c878636
- Sources/BetaCore/OrdinarySaveEpochPolicy.swift: fc282985282f4675e959b46a6fb224049f12c524
- Sources/BetaCore/NativeBookRestore.swift: 6d9ea5b2fb69e37ed31e785fa217efb066f098f8
- Sources/BetaCore/DAVBookRestore.swift: c3ef573899df4d753340b1c9b12f23454652f582
- Sources/BetaCore/DAVBookAdmission.swift: 21132939466196923764273c6d6f69fae220d942
- Sources/BetaCore/DAVBookDiskSnapshot.swift: 8b1cc4dfd10cbb2ff96172f9d65f8cd4bb77748a
- Sources/BetaCore/RegionalSettings.swift: e7af1f1539f8a50bc59dad3735133a02ecfc4d92

## Tatsächliche neue Prüfung
Swift 6.2.1, x86_64-unknown-linux-gnu; kein macOS. Aus Contract.swift den vollständigen Abschnitt ab public enum Document bis EOF (einschließlich JSONKeys) übernommen, 7332 ASCII-Bytes, FNV-1a32 75dcec1f auf API-Text und lokal gleich; lokaler SHA256 bd681571ab9421ce04ece65d37ad66c1d0465756bd267122ee813f87e5a85656. OpaqueUTF8Identity.swift vollständig übernommen, Git-Blob lokal verifiziert wie oben; SHA256 c9e9ba22e7388eb4e1ae0b110101c51198500b1f00a97cae796d01ee8ba06c03. Unveränderte BetaError-Definition und Foundation-Import ergänzt; Request nicht benötigt. Kompilierung mittels swiftc DocumentWithImport.swift OpaqueUTF8Identity.swift main.swift -o check511, anschließend ./check511. Synthetische Eingaben, reale Linux Foundation, keine Parser-/Dictionary-Doubles. Identische Tag/main-Blobs: einmal ausgeführt, nicht doppelt gezählt.

Tatsächliche Ausgabe:
```
PASS canonical equality but distinct opaque IDs
PASS true duplicate 0
PASS true duplicate 1
PASS true duplicate 2
PASS distinct pair rejected safely 0
PASS distinct pair rejected safely 1
PASS distinct pair rejected safely 2
PASS distinct pair rejected safely 3
PASS book admission rejects nested pair
PASS Foundation Swift dictionary collapses canonically equivalent keys on Linux
PASS noncolliding keys roundtrip
PASS field replacement protected 0
PASS field replacement protected 1
PASS field replacement protected 2
PASS unchanged field
PASS escape spelling preserves identity
PASS record replacement protected
PASS opaque records coexist and reorder
PASS actual duplicate record ID protected
PASS crossed unknown fields protected
PASS depth limit protected
TOTAL 21 passed / 0 failed
```

Der direkte Gegenversuch ohne Produktguard mit JSONSerialization und Cast auf [String:Any] ergibt auf Linux für {"caf\\u00e9":1,"cafe\\u0301":2} genau einen Schlüssel. Die Produktmethode lehnt dieses gültige Paar dagegen ausdrücklich ab, auch im verschachtelten Buch. Das ist kein nachgewiesener Datenverlust des Produkts, sondern eine bestätigte Darstellungsgrenze. Echte gleiche dekodierte Schlüssel werden getrennt abgewiesen. No-loss-Feld-/ID-Zuordnung bleibt geschützt. Der vollständige Swift-BetaCore/XCTest-Lauf wurde nicht ausgeführt; git ls-remote scheiterte DNS (could not resolve host github.com). Keine neuen Mac-, AtomicStore-/Verschlüsselungs-, WKWebView-, DAV-/Export- oder Geräteprüfungen. Keine privaten Daten gelesen.

## Rest
AtomicStore.commit validiert vor jedem Schreibvorgang über Document.object; OrdinarySaveEpochPolicy.prepare, NativeBookRestore, DAVBookDiskSnapshot und RegionalSettings nutzen Document.plain/Dictionary-/Foundation-Pfade. Ein bloßer Scannerpatch würde diese Grenzen nicht beseitigen. Nächste Implementierung: eine verlustfreie byteidentische Objektmitgliedschaft durch alle Ganzbuchpfade; separate typed projections nur für bekannte Felder, keine ASCII-Ersatznamen, keine Autoritätsänderung. Native Tests Intel/ARM: verschachtelte NFC/NFD-Paare und Werte nach Save/Readback/Reopen/Export erhalten, echte Duplikate weiterhin ablehnen, Recovery/Restore/Epochen/Paket prüfen. Keine alte Patchanwendung und kein neuer unvollständiger Produktpatch.

## Release-Abgleich
GitHub v2.0.34 publiziert 05.12.2026 10:18:36 UTC (Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1); direkte Notes 1.0.22 in v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, 05.12.2026 03:45:16 UTC. Microsoft Store 2.0.34.0 laut #113 öffentlich, signiertes Paket nicht selbst geprüft. [F-Droid-Katalog](https://f-droid.org/en/packages/io.gitlab.maik3531.magnolienotes/) im Web-Suchstand zeigt 1.0.21, hinzugefügt 04.11.2026; Cache 3 Wochen alt, kein Live-Nachweis für 06.12.; GitLab !60603 nicht abrufbar. F-Droid 1.0.22 nicht bestätigt. Keine Pakete geladen, keine eigene Veröffentlichung.
