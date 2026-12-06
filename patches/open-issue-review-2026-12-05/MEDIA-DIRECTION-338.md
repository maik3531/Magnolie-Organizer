# #338 – Medienrichtung und sicherer Originalrückweg (06.12.2026)

## Basis und Koordination
main `9655e347355384fc30429ccccb41bded9f43ddbd`; Desktop v2.0.34 @ `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`; Notes 1.0.22 unter v2.0.31 @ `3d3a968241b0abc693689f03de3ac16aecbdbd8a`. Release-/Tag-/Assetdaten und offene PRs geprüft. #338 mit allen 27 Kommentaren, #330/#389/#398/#399, #914/#930/#931, #113/#128/#691 und Fortsetzung gelesen. Lesende Neubewertung des Zwei-Wege-HOLD, keine eigene Implementierungsreservierung; keine konkurrierende Arbeit am aktiven #914/#930/#931. Kein neuer Produktpatch.

## Vollständige Quellen (Git-Blob, Release → main)
| Pfad (relativ zum Repository) | Release | main, falls abweichend |
|---|---|---|
| magnolie-organizer/bin/magnolie_media_sync.py | bcda00176c7d4667e1beb83fd0b76e7776f3af4a | gleich |
| magnolie-organizer/bin/magnolie_media_transport.py | 7b4adc0e96e8f755d6fa148f98dc7f5ba555f7f8 | gleich |
| magnolie-organizer/bin/magnolie_file_desktop_connection.py | 16fcf4861dc8c44b6904654fa874d482ee227c10 | 11a2f4cd3e2c2a79c8ba84ce652fa6ddd9685096 |
| magnolie-organizer/web/anwendung.js | f61b99afa2011f57b0d504378ef008bb3cbe2bd3 | 4bb27188fc1ecc12cb14f38479fd1ad75c262534 |
| magnolie-organizer-windows/MediaSyncSettings.cs | 19d173141eb1183d0203cf3cb08f4d14b628547c | gleich |
| magnolie-organizer-windows/app/web/phone-media.js | cb51bd8216acf8db57e3aaef4400bc27ea7c90ce | gleich |
| magnolie-notes/.../telefon/MediaSyncSettings.kt | 6aa1eedef1b3ce91e99dfe3a31585ededd1f3ecd | gleich |
| magnolie-notes/.../telefon/MediaSyncTransport.kt | 5a4d8488fb3e46227344df6a31d36fa266ba5d37 | gleich |
| magnolie-notes/.../ui/MedienSyncEinstellungen.kt | ead9d32d4e3adbb3e11fc51b3a41b0db752dd89f | gleich |
| contracts/media-offer-v1-vectors.json | 8cd773773ba79ebde0a8355dfe19d22196b6c2c6 | gleich |
| magnolie-organizer/pruefungen/test_media_transport.py | 280980cd34b0cbecfbfd963ce26601db9e36fd6f | gleich |
| magnolie-organizer-windows/tests/DeviceFileSharedTransportTests.cs | 75f24bf09e0f17346b0df52091648ef5667258cc | gleich |
| magnolie-organizer-windows/tests/MediaSyncSettingsTests.cs | 7c0ca38aeee75ef85d8a6e8bdb40af5574fc5a23 | gleich |
| magnolie-notes/.../telefon/MediaSyncStorageTest.kt | 0eb392264ca417b86584d79244450ed4331bbd1e | gleich |
| magnolie-notes/.../ui/MedienSyncEinstellungenUiTest.kt | c9425470d3aff308242f95bb43087e59c415a5c6 | gleich |

15 Dateipaare, 13 identisch. Notes-Quellpfade unter app/src/main/java/io/gitlab/maik3531/magnolienotes bzw. app/src/test/java/io/gitlab/maik3531/magnolienotes. Historische Fixcommits 54833258, e7032514, 3f4b69ca, bb967f45 und 9b2feb7f gelesen. 29 automatisierte statische Textbedingungen je Pin (58/58), keine Laufzeittests: Default phone_to_pc, manual, Videos OFF, Import-Scope erzwingt effektive Einwegrichtung ohne Änderung des gespeicherten Werts; Linux-Intent-HOLD, ACK/Echo, Start/Schedule/Worker-HOLD; Windows/Notes-Intent-Richtung und Two-way-Guard; UI deaktiviert die neue Zwei-Wege-Wahl, Löschoption bleibt gesperrt; kanonischer positiver Angebotsvektor pc_to_phone. Testquellen für gespeicherte Zwei-Wege-Wahl und ACK ohne Transferabsicht erhalten. Historische native/JVM-Tests nicht neu ausgeführt. Alte Korrekturen nicht erneut anwenden. Insbesondere historische rote Windows-CI mit altem two_way-Vektor ist kein aktueller Produktbefund.

## Offene Semantik
Die getrennt gewählten Einwegrichtungen, einschließlich neuer PC-Dateien als neue Galeriezeilen, sind nicht dasselbe wie bidirektionale Änderung eines bereits vorhandenen Android-Originals. Die früheren Codex-Nachweise ([#330 Abschluss](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7442830414), [#914](https://github.com/maik3531/Magnolie-Organizer/issues/914#issuecomment-7453833259)) sind Fremdnachweise auf den dort angegebenen Paketpaaren; der reguläre Abschluss bleibt wegen #930/#931 und separatem SAVED/Readback-Abbruch offen. Keine Freischaltung von two_way, kein Neuinsert als Ersatz für bestehendes Original. Aktuell gelesene offizielle [Android-MediaStore-API](https://developer.android.com/reference/android/provider/MediaStore) und [Media Storage Guide](https://developer.android.com/training/data-storage/shared/media): createWriteRequest erteilt Schreibzugriff; Generationen dienen Änderungserkennung und benötigen Versionsprüfung. In diesen dokumentierten Schnittstellen kein Nachweis eines atomaren generationsgebundenen Datei-Byte-Ersetzens an derselben URI. Das ist keine universelle Unmöglichkeitsbehauptung. Erst geeignete vertraglich bestätigte API plus konkurrierende Änderung, gleiche ID, gesicherte Altbytes, Widerruf, Null-Insert, Wiederanlauf prüfen. Typisierte dauerhafte Löschereignisse und Nutzerentscheidung zur PC-Sicherung offen; nicht aus gefiltertem Inventar oder fehlender Lesbarkeit löschen. [#389](https://github.com/maik3531/Magnolie-Organizer/issues/389#issuecomment-6656075424) hebt eigenen Android-Papierkorb als Pflicht auf; #392 PC-Aufbewahrung bleibt. #398/#399 geschlossen mit abgegrenzten historischen Nachweisen, nicht doppeln. Kein Produktfix auf Verdacht, keine native oder physische Abnahme.

## Ergänzender #924-Nachtrag (neue Codex-Lieferung)
[Issue](https://github.com/maik3531/Magnolie-Organizer/issues/924#issuecomment-7454686075) und [Übernahmeabgleich](https://github.com/maik3531/Magnolie-Organizer/issues/924#issuecomment-7454735379), [Patch](https://github.com/maik3531/Magnolie-Organizer/blob/f96d7798053c2a450cdccd38ef83310d6e8741e9/patches/issue-924/windows-media-grants-924.patch). Der frühere reine Windows-Quellverdacht ist durch Codex jetzt reproduziert. CI-API unmittelbar gelesen: [Rotlauf 47629323678](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47629323678) @ d4891725053af52f92d780d8523f3f848f27ad6e beide Jobs failure; [Grünlauf 47629649951](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47629649951) @ 49874443f48313da49cfda4fd22a2a3ac9118df3 beide Jobs success. Archivierte Gruppenzahlen 37/37 Windows, 27/27 Ubuntu laut Codex. Eigene strikte Unified-Diff-Textprüfung auf aktuellem main: alle 11 Hunks über 6 Dateien (3 neue Pfade mit 404 vor Anwendung), 6/6 erzeugte vollständige Texte exakt gleich Kandidatenquelle:
| Datei | Basisblob | Zielblob |
|---|---|---|
| .github/workflows/windows-media-grants.yml | neu | 65d300cddb319c33d88074c087e1b71c59e393e7 |
| magnolie-organizer-windows/DeviceFileConnectionMetadata.cs | 86cd2126ffe9f1980669848efd332200f6440fbb | d9e1e17e403aa216089c4a5c74873582c14fc4eb |
| magnolie-organizer-windows/tests/DeviceFilePersonalGrantIsolationTests.cs | neu | 0f45253cf29eee80e8644d8f1598e36337bf962d |
| magnolie-organizer-windows/tests/PhoneCameraParentTests.cs | db69f27ac1f844e364b10daaca0162b731194b8c | 373e50260e3f5b9543ec1ff792adb5bb45671b38 |
| magnolie-organizer-windows/tests/Program.cs | 3eeaa1b5471d5771f332b33293693ac1a4e588a5 | 97815683798660bcefb26fa7e0619ed229527bdb |
| magnolie-organizer-windows/tests/MEDIA-GRANT-ISOLATION.md | neu | c10fc80d21639d74f38ab216733845a45088b4b1 |

Patchblob 900ad5069227dc0b4ee0d13bf8f308ea6c55eb28; SHA-256 laut Codex-Prüfdatei 5eacbf6326ef69cc97da88e867b9a1f1e8109c7496482769272eff1c4a162188. Keine eigene binäre SHA-256-Berechnung oder C#-Ausführung. Korrektur nur am etablierten Original-Medienleser, kein allgemeines Grants-Bypass; exakte validierte höhere Revision, andere Freigaben weiterhin Vergleich, ACK und SAVED-Recovery getrennt. Patch aktuell/anwendbar auf main, nicht übernommen; keine konkurrierende Neulieferung, Direct-/Store-Paketabnahme separat. #931 laut Codex aktiv und unabhängig.
