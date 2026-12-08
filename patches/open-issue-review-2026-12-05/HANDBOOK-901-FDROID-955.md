# #901 Windows-Handbuch / #955 F-Droid-Gate – Neubewertung 08.12.2026

Basis main `e002438e3594f0102c76f7ca9370ab6602b55584`, Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. Öffentliche Release-Liste (10 jüngste) und Tags erneut gelesen. Notes 1.0.22 unter v2.0.31 `3d3a968241b0abc693689f03de3ac16aecbdbd8a`; Notes-Quelltag `0a3a981a7b9461c09794a171e6f2c204a41f0a6c`. F-Droid 1.0.21/21 am 04.11.2026, [live gelesen](https://f-droid.org/en/packages/io.gitlab.maik3531.magnolienotes/). Mac/Tablet 1.0.1 Beta unter Gesamttag; genaue installierte Binärquellbindung nicht neu bestätigt. Microsoft-Store-Seite nicht abrufbar, keine neue Store-/Play-Version behauptet.

## #901

[Issue-Nachtrag](https://github.com/maik3531/Magnolie-Organizer/issues/901#issuecomment-7505652994) · [Ursprüngliche geprüfte Lieferung](https://github.com/maik3531/Magnolie-Organizer/issues/901#issuecomment-7423729188) · [Übernahme](https://github.com/maik3531/Magnolie-Organizer/commit/ae9d8123967ad2643b274294e0db1874d884b53d).

Der alte 24-Dateien-Patch (inkl. ARBEITSSTAND) ist historisch; die fachliche Übernahme betrifft 23 kanonische Handbuchdateien plus PortHandbook.js. Alle 24 vollständigen Git-Blob-IDs des Übernahmecommits sind identisch auf main; main 12/0 Commits gegenüber Übernahme. Release-Tag divergiert gegenüber Übernahme (74/32); alle 24 Blobpaare unterscheiden sich. Kein alter Gesamtpatch erneut anwenden. Keine neue Implementierungsreservierung.

Neu ausgeführte statische Extraktion: parse die beiden JSON-kompatiblen Objektliterale installing-the-organizer und version-and-updates in platform.js; je 20 Sprachen, prüfe exakte Store-URL, Setup-Dateinamensmuster, ZIP und Microsoft-Store-Nennung. Ergebnisse:

| Bedingung | Tag v2.0.34 | main |
|---|---:|---:|
| Store-URL in Installation | 0/20 | 20/20 |
| Setup-Dateiname vorhanden | 20/20 | 20/20 |
| ZIP-Nennung in Installation | 0/20 | 20/20 |
| Microsoft Store im Updatekapitel | 0/20 | 20/20 |

Sprachen: en,de,ar,be,cs,da,es,fr,hi,hsb,it,ja,nb,nl,pl,pt,ru,tr,uk,zh-cn. platform.js Tag fe152b021aa5d06d0f1e5f0d87ba2189580ffc47; main f8ab56406475d9842ed73bcffbbbb9fd3c6f96eb. PortHandbook.js Tag 1106643327e69721153f35f246317136480cdc54; main f7832d64b9b8fec3f… (vollständige ID im verlinkten Übernahmecommit).
Die Projektion enthält in main platform.js, im Tag nicht. Zur Laufzeit werden die englischen Varianten über gettext übersetzt; die statische Extraktion ist kein Test der tatsächlich projizierten Sprache, Laufzeitversion oder gerenderten Seite. Historische 80 DOM-/15 Varianten-/170 Seiten-Prüfungen nicht wiederholt. Native Binär-/Store-Abnahme offen. #892, #923, #913 getrennt.

## #955

[Neue Lieferung](https://github.com/maik3531/Magnolie-Organizer/issues/955#issuecomment-7504905039) · [PR #957](https://github.com/maik3531/Magnolie-Organizer/pull/957), offen, ungemergt, mergeable=true, exakt 1/0 Commits auf main, 32 Dateien. Kopf fea9f1b1b411b8b1f32b5906428e1a17740b3bca. Beide vollständigen veröffentlichten Testlogs rückgelesen: 26 Tests in 76.918 s (master e9dcaa11bccec6c0376563055756f7d96eb45ce5) und 70.632 s (stable 2.4.6), jeweils OK ohne Skip. Referenz-JSON dokumentiert APK 1.0.22/22, App-ID, Signatur-/aapt-Exitcode 0 und übereinstimmenden Zertifikatpin, keine Installation oder Reproduktion. CI-Job-API bestätigt auf exakt demselben Kopf beide [Gate-Jobs](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47979923641) und beide [Storage-/Windows-Update-Jobs](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47979923668) erfolgreich. Kein eigener neuer Lauf dieser Suiten; Fremd-/frühere Nachweise. Keine neue Prüfung gegen Live-MR-Datei. Rezeptkorrektur in fdroiddata, generische Referenz, reproduzierbarer schlüsselfreier Bau und installiertes Upgrade, Katalog und privater Publisher offen. Keine APK-Selbstinstallation.

## Gesamtstand
107 offene Issues und 4 offene PRs (#957, #953, #952, #951); exakter Nummernabgleich. 8 ohne fachliche Einzelprüfung: #595, #892, #923, #930, #931, #934, #936, #938. #930/#931/#934/#936/#938 fremde aktive Umfänge erhalten. #923 Handbuchbearbeitung ebenfalls nicht doppeln. Nächster freier Kandidat #892, vorhandene Bild-/Layoutlieferung und tatsächliche Ausgabe prüfen; #595 PAD-Anfragen separat. Kein neuer Produktpatch, kein main-Merge, kein Release, kein Issue geschlossen, keine Pause.
