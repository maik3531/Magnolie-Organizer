# #785 – Mac-Importparität, Aktualitätsprüfung 06.12.2026

Basis main `ae9d8123967ad2643b274294e0db1874d884b53d`, Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b` (Mac 1.0.1). Fachissue [Übergabe](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7451615965). Keine eigene aktive Implementierungsreservierung. Der aktuelle Thread enthält 39 Kommentare vor Übergabe; Codex-Handoffs 582acd08/cb898d00 sind abgeschlossen. [#902](https://github.com/maik3531/Magnolie-Organizer/issues/902#issuecomment-7416900187) ist separat geschlossen mit dokumentiertem nativem Wiederholungsimport beider korrigierter DMGs; keine neue Paketprüfung. #898 getrennt.

## Quellenvergleich

Vollständige Quelldateien auf beiden Pins geladen; Gitblob-IDs:

| Datei (unter Magnolie-Organizer-macOS-Beta/) | main | Release |
|---|---|---|
| ImportHelper/helper.py | b2b0cd8e3dbddcf1823522c83e9c410a8276fb75 | identisch |
| Sources/BetaCore/FileImportProtocol.swift | 7ee6892bdc01f6dd01aa4bf942d46c2437a7f1dd | identisch |
| Sources/MacBeta/FileImportHost.swift | e30afbb250d005850df1b7813b1392cba231bc7e | identisch |
| Projection/device-import-page.js | b2bd8bcef75b294aa10ae617becd22072e14a79c | identisch |
| tools/project_import_helper.py | 5580f47dc99b0d669a384ce1eed0455b49611862 | identisch |
| Resources/ImportPython.json | d9e3c70db90cef5c5f253c68b713e5a45ed12cb5 | identisch |
| tests/test_import_helper.py | 3e60d3d119f2a6fddbe0b0cb49d957aae516bdf7 | identisch |
| Sources/MacBeta/main.swift | 6f5716cfbe21be688981b580407747035a1735ed | 021e83464a859f3449f99599b3262168362b0759 |
| Projection/file-import.js | 5a0df0bdb2678492017dfa629fde6a5986551d4b | a1b0dd13afc178b19792eee30ed4c3cd63839378 |
| tests/file_import.mjs | 5348b0d86781da9fa3010d4f7ee21ce7a8ccf28b | 95cdff32f07ca9d555c0fa568ebfaa75843aea40 |

Helper und FileImportProtocol erlauben ics/lotus/vcf/claws/ldif/muell, Host hat zugehörige Picker-Erweiterungen, Import läuft über prepare/commit/cancel und SaveACK. Eingabe 32 MiB, Ausgabe 96 MiB, Quellen-/Manifesthashbindung, keine beliebigen Rendererpfade. Testquelle enthält OR6-/ICS-/CSV-/VCF-/LDIF-/ZIP- und negative Integritätsfälle; nicht neu ausgeführt. Projektor markiert Gesamtarchiv ausdrücklich unavailable. Apple-Quellkopien sind kein vollständiger Providerabgleich.

## Discovery

SystemAccounts.swift auf beiden Pins und historischer Basis exakt a92d6d127e064a2ed09b09c3fa1b7cf809bee9dd. Original listSystemSources auf main textidentisch zu 8b319a8fa90a59f3124554b5275a3b340b1cdc62. Der gemeinsame status fängt Contacts-Lesefehler ab und listSystemSources ignoriert fehler. Fehlercallback besitzt keine Generationsgrenze; closePending fehlt an Start/Erfolg. Bestehende Teilpatches in Reihenfolge [Lebenszyklus](https://github.com/maik3531/Magnolie-Organizer/blob/c114c823313bd6e7a7e9b83be729bfb73be267cd/patches/codereview-macos-discovery-2026-11-29/discovery-785.patch) (Blob 8fd3425d0d70ffd4e9cbb0d7ce595c0afd2d8fdc), dann [Discovery scope](https://github.com/maik3531/Magnolie-Organizer/blob/51415ef1381afbcdb31cde8f8bc6f2b14ba67fde/patches/codereview-macos-discovery-scope-2026-11-29/discovery-scope-785.patch) (Blob b26954d7c57605baa5f7adcd72a04d4dcbf7d63b). Für jeden Hunk genau einen exakten Alttext-Anker gesucht, durch Neutext ersetzt, dann umgekehrte Reihenfolge mit vertauschten Seiten. Main: 2+3 vorwärts, 3+2 rückwärts; Release: identisch; beide Originaldateien exakt wiederhergestellt. Das ist Textanwendbarkeit, kein git apply. Historische 11/21→21/21 je Patch unter Swift/Linux mit Doubles; keine neue Laufzeitausführung.

## Archivserie

Alle 13 Artefakte erneut geladen (Gitblobs):

| Teilpatch | Blob | Bewertung |
|---|---|---|
| payload | 056c6deb0bd39a5d578b8fc05a2fb1a3f38b3eb3 | 3 vorhandene Kontexte passend; 2 neue Dateien fehlen |
| encryption | b8228450c210b7d77e9e3c6d5efd64482a481e73 | 3 Kontexte passend; 2 neue Dateien fehlen |
| helper | 8cf74d362741f0f57eb7ee4f0d463f6c22f5d1a3 | 4 Kontexte passend nach payload/encryption |
| native-protocol | 78cbebf2ec54553773ee44e4ff89ead304ffd8bc | neue ArchiveImportProtocol-Datei fehlt |
| pipe | 136b8d6c444c73e1dd40e9e08e6857beafd58dde | neue Pipe-Datei fehlt; Abhängigkeit |
| selection | 0bb17c5a4db7d9d85fbb519c70f7c20c18082b80 | Selection und Host fehlen |
| device-settings | c4d79bbb7793b6605ef98211653b777226dd26e6 | neue Dateien fehlen |
| task-graph | 0a453bb3999dff79a9e55e82787de7d3b32dd9d9 | neue Datei fehlt |
| normalization | 505bf260663598a8f3d0b76327bb86f4ae12f10f | neue Dateien fehlen |
| exact-book | 6d83d5fbfb01f8ff0a19da11c402193cb9ca775d | neue Reader-/Testdateien fehlen |
| exact-receipt | 4471a22dbfab6387d76d155647b6ebe21b27948b | benötigt Archivhelper, Protocol, Pipe |
| kind | b0f659567eeb18b5e4cb64703c5aa6c853376c3d | benötigt Selection |
| exact-representability | 74918c68c2ceffeeaa28964a0e157fc71477d07b | geladen; keine neue vollständige Hunkprüfung |

Die ersten drei Patches in dieser Reihenfolge auf geladenen main-Texten geprüft (ein eindeutiger Alttextanker je Hunk, neue Dateien im temporären Textmodell angelegt). 10 vorhandene Kontexte passend. Keine vollständige Serienanwendung oder Buildprüfung. Beide vollständigen Git-Trees enthalten keine Archive*-Quellmodule unter Mac. Kein Archivformat im laufenden Helper. Historische Teilprüfungen nicht als aktuelle Gesamtfreigabe ausgeben; die gesamte Reihe ist abhängigkeitsgebunden und fachlich unvollständig. Restore-/Recovery-/Epoch-/SaveACK-Handoff und UI, lokale Quellenautorität, native Monterey-/Intel-/ARM-Abnahme offen. Keine Lockerung der #511-Schutzgrenzen.

## Grenzen

Lokaler git ls-remote scheitert mit DNS-Fehler Could not resolve host: github.com. GitHub-Connector-Lesen funktioniert. Keine neuen Laufzeittests, keine privaten Dateien, kein Produktpatch, kein Produkt-main-Merge oder Release. Nächster eigener P1-Aktualitätsabgleich #536 ausschließlich lesend, keine Audio-Startproben/Änderungen.
