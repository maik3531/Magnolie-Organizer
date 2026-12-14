# 14.12.2026 – #1213 reguläres Windows-Archiv und getrennter #1222-Testbefund

Basis: 437fd8f0a619d1e2025267d279219c09a03551a6; [Releases](https://github.com/maik3531/Magnolie-Organizer/releases) 17, Tags v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 Beta (keine stabile Ausgabe belegt), Notes 1.0.22 direkt; keine neue Store-/F-Droid-Abnahme.

## Tatsächlich rückgelesene Originaljobs

- [Main-Archivjob](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49229037527/job/151448340565): GUI-Preflight success, 603/603 CoreTests. Log 07:39:48 UTC: TEST START contact-duplicate-name-keys.js; TEST END status=0, signal=none, error=none, elapsedMs=111. Dialogtest status=0, 1455 ms. 156/158 JS-Prüfprogramme. Ausschließlich localization-completeness.js (de: key set differs from POT) und web-smoke.js (de: missing/fuzzy Imported school holiday calendars), bekannt #161. Keine Transport-ZIP-/installierte Paketabnahme. [Fachnachtrag](https://github.com/maik3531/Magnolie-Organizer/issues/1213#issuecomment-7691570015).
- [Separater PR-Archivjob](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49228886926/job/151447855601): 602/603 CoreTests; TelefonMessageException: invalid_schema in DeviceFileSharedTransportTests.ManualGuardsAsync Zeile 227. Exakter Testblob 75f24bf09e0f17346b0df52091648ef5667258cc identisch auf a9be1cbb und main; Zeile 226 nutzt zwei unabhängige DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()-Ablesungen für -61000/-1000. Differenz der Ablesungen +1 ms ergibt 60001 ms statt 60000 ms. Der aktuelle Hauptlauf bestand diese Testgruppe, ist kein Nachweis der Behebung. #1222 Codex meldet Ein-Ablesungs-Fix, Validator-Gegenprobe und Linux-Kompilierung, DPAPI-Grenze; privater Commit 9e580000 per Contents HTTP 404. Kein eigener C#-Test/keine Implementierung. [Fachstand](https://github.com/maik3531/Magnolie-Organizer/issues/1222#issuecomment-7691349366).

## Weitere Änderungen

- #936 [Hostnachweis](https://github.com/maik3531/Magnolie-Organizer/issues/936#issuecomment-7691513109) laut Codex: 4.294.967.419 synthetische Bytes, 65.537 Blöcke, fehlender und beschädigter Schlussblock erkannt, 65.659 Bytes erneut geschrieben, unabhängiger Digest-Readback. Kein eigener Lauf/kein echter WLAN-/Internettransfer. #922/#923 und Draft #1221 gelesen; keine Wiederholung.
- #128/#691/#912/#161 jüngste Threads erneut gelesen; keine Doppelarbeit, #912 alter Quellbefund aus vorigem Lauf, Main unverändert. Kein neuer Produktpatch, kein CI-Start, kein Merge/Release. 133 offene Fachissues, 15 PRs; vollständige fachliche Einzelprüfung und Abschlussbedingung offen.

Nächster Schritt: nach frischem Koordinationsabgleich einen unabhängigen freien P1-Produktumfang bearbeiten; #1222/#161 nicht duplizieren, #1213 keine unveränderte Wiederholung.
