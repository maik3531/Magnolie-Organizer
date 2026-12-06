# #571 – Windows-In-App-Update: historische Downloadfrist und signierte Release-Metadaten (06.12.2026)

## Basis und Koordination

Release v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026 10:18:36 UTC), Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 (Mac-DMGs nicht notarisiert laut Assetnamen); direkte Notes 1.0.22, v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a. Main ae9d8123967ad2643b274294e0db1874d884b53d. Aktuelle Release-/Tag-/Assetmetadaten und 94 offene Issues (Seite 2 leer), keine offenen PRs. Store 2.0.34.0 laut #113/7446985493, öffentliche Seite hier nicht abrufbar. F-Droid-Suchstand 1.0.21, Stand der Katalogseite drei Wochen alt, Play Store nicht verifiziert. Keine neue Paketbyteprüfung.

[#571](https://github.com/maik3531/Magnolie-Organizer/issues/571), beide bisherigen Kommentare und Timeline gelesen; keine aktive Reservierung. Nutzerpräzisierung 6851815436 unterscheidet erfolgreiches Update mit schlecht sichtbarer Wartezeit von ursprünglichem ungeklärtem Bericht. #590 abgeschlossen (0e75ed4252a1e773eb51938abb47add14f7ab63b); #594 abgeschlossen (anderer Archivprüfungsumfang). Keine erneut gestartete Installation, UAC, private Korrespondenz oder Geräteprüfung. Eigene Arbeit rein lesend.

## Neuer konkreter historischer Befund

v2.0.29 @ 9cfaee9aa108c442eb739fc96894dd86a9bcc730: WindowsUpdateService verwendet einen einzigen DeadlineHttp-Client mit 30 s für Manifest und Paket. DeadlineHttp setzt CancelAfter und bindet den Antwortkörper an die Frist. Die GitHub-Release-Assetmetadaten für v2.0.30 @ 067c38934b539943d8e1720abafd8a80b401d797 weisen 174431464 Byte für Magnolie-Organizer-Windows-2.0.30-Setup-x64.exe aus. Rechnerisch mindestens 46,515 Mbit/s Nutzdatenrate für 30 s, ohne Verbindungs-/Schreib-Overhead. Bei entsprechend langsamer Übertragung ist diese Frist ein plausibler Abbruchmechanismus; keine Messung der damaligen Verbindung und kein Ursachenbeweis. v2.0.30 enthält bereits separaten Paketclient mit 10 min; Manifest bleibt bei 30 s. v2.0.34 und main behalten diese Trennung, beide RAW-/Registry-Paketpfade zugelassen. Alten Fix nicht erneut entwickeln oder Zeitgrenze pauschal erhöhen.

## Vollständige Quellblobs

| Datei | v2.0.29 | v2.0.30 | v2.0.34 | main |
|---|---|---|---|---|
| magnolie-organizer-windows/WindowsUpdateService.cs | 2be80814558f319abb57d6c5823f38bb7fd7e81e | 4f31b92248121355bf81673a40eb2c3f663a8129 | c2993ca8d1236b58d0660157ac02d7f63148bc2b | c2993ca8d1236b58d0660157ac02d7f63148bc2b |
| magnolie-organizer-windows/DeadlineHttp.cs | b36b2714c683fc836fabf1c99fab110f9b7d2e15 | b36b2714c683fc836fabf1c99fab110f9b7d2e15 | b36b2714c683fc836fabf1c99fab110f9b7d2e15 | b36b2714c683fc836fabf1c99fab110f9b7d2e15 |
| magnolie-organizer-windows/tests/WindowsUpdateTests.cs | 3515cd6d87e2ef0842ae1f67fb9d3f1a3f123057 | 86b458a68fc740741966337d5f6b0fd40df779b6 | 6cca136e70e94310d83e9718ff94ec4b674d42fb | 6cca136e70e94310d83e9718ff94ec4b674d42fb |
| magnolie-organizer-windows/tests/update-waiting.js | noch nicht vorhanden (404) | noch nicht vorhanden (404) | 383bc0a30c0567b7543571f1637212c1f0e3462d | 383bc0a30c0567b7543571f1637212c1f0e3462d |
| magnolie-organizer-windows/vm/TestInstallerUpdate.ps1 | b4729424711741f2cf1cacac3983131a66a71330 | b4729424711741f2cf1cacac3983131a66a71330 | b4729424711741f2cf1cacac3983131a66a71330 | b4729424711741f2cf1cacac3983131a66a71330 |
| magnolie-organizer-windows/installer/MagnolieOrganizer.nsi | f8880bb7012bd9f6dee314548131f624e6763a1a | f8880bb7012bd9f6dee314548131f624e6763a1a | b7a043499f3bc31125fa732ff1fd39ee4a865258 | b7a043499f3bc31125fa732ff1fd39ee4a865258 |
| magnolie-organizer-windows/app/web/anwendung.js | f94aa5ad7989fe9af5b63e66a1500d21125ea382 | 48729d11b9cec23afdfdb939a0a28c7cbdc7aa6a | 234660842c215f55f3374da28e3821bf12de8b7f | 30a1317c33ecf88471f1ba3d1af43409a0237ad6 |
| magnolie-organizer/web/anwendung.js | f90bd2631b20b38586d00c9b70104affeb8eb537 | 7f978c99a2002d2dfd7dfb31a755304e1f9f7b30 | f61b99afa2011f57b0d504378ef008bb3cbe2bd3 | 4bb27188fc1ecc12cb14f38479fd1ad75c262534 |

6/8 aktuelle Programm-/Testblobs identisch. Beide Webdateien wurden weiterentwickelt, aber die beiden Update-Resultatmethoden sind jeweils auf Tag/main textgleich, Wartezustand/Doppelstartschutz weiterhin vorhanden. Bei negativen Download-/Installationsantworten wird die UI freigegeben. Windows speichert zusätzlich den Fehlertext; die positive Vorbereitung quittiert nur den gestarteten Installer, keinen erfolgreichen Installationsabschluss. Die acht historischen DOM-Fälle wurden nicht blind wiederholt. Native Tests enthalten separate 30-s-/10-min-Fristen, URL-/Signatur-/Hashprüfungen, erneute Hashprüfung vor Start und Ablehnung manipulierter Pakete. Keine C#-/DOM-/Windows-Neuausführung.

Installer trennt Programmordner und persönliche Daten, verwendet verwaltete Dateimanifeste und Backup-/Rollbackpfade; VM-Skript prüft Erhalt einer fremden Datei bei erneutem Setup. Das ist keine neue native Daten-/Rollbackabnahme und ersetzt nicht den isolierten tatsächlichen In-App-Updateweg. #884 enthält eigene native Paketabnahme, nicht automatisch gleichbedeutend mit vollständig nachgewiesener In-App-Aktualisierung.

## Unabhängig ausgeführte Metadaten-Gegenprobe

Die Repository-Datei update.xml im Tag v2.0.34 enthält den zuvor veröffentlichten Stand 2.0.30 (Blob 9d3d6e1e209c61d69bef693082f38eaf213e100c); main enthält 2.0.34 (Blob 37dc74aa3835d96a488b8d05dfe33baa044a9830). Das ist kein Beweis für einen veralteten Live-Feed. Produktiv liest Windows die GitLab-Raw-URL, nicht die Tag-Datei.

Python cryptography Ed25519PublicKey: aus den tatsächlichen XML-Feldern und dem gelesenen CanonicalMessage-Format (13 Feldzeilen, abschließender LF) den Signaturtext rekonstruiert, öffentlichen Schlüssel aus WindowsUpdateService.cs benutzt, Signatur geprüft und anschließend Windows-Paketdigest gegen 64 Nullen ersetzt; die veränderte Nachricht muss InvalidSignature auslösen. XML aus exakt wiedergegebenen Feldern und Format rekonstruiert und SHA-256 mit GitHub-Assetmetadaten verglichen:

| Version | Signatur | Manipulationsprobe | XML Länge / SHA-256 entspricht Release-Metadaten | Windows-Installer SHA-256 entspricht Release-Metadaten |
|---|---|---|---|---|
| 2.0.30 | gültig | abgewiesen | 1648 / 049dec92e027d7337a1aa8731483d74ece40291fbf387e1408a637bfed8d575a | 5d410880677fe764396596d7609aaa581d93737dda8e06e3c983c04a85dbba2e |
| 2.0.34 | gültig | abgewiesen | 1648 / f39447ccbdbf919d324e62baa4aebf7420904e02b9d01f39686259b1f2e2850d | b328140b4fee65aebc51d9d63e7b599d0d15db668953d3958845b28174b55895 |

Beide XML-SHA-256-Assertions bestanden tatsächlich, ebenso beide Signatur-/Manipulationsproben. Kein Abruf der Installerbytes, keine Authenticode- oder C#-Laufzeitprüfung. Live-GitLab-Raw-Manifest und GitHub-Release-XML-Download im verfügbaren Webzugriff nicht abrufbar. Deshalb keine Behauptung über heutige Erreichbarkeit/Byteidentität des GitLab-Mirrors.

## Bewertung und nächster Schritt

P1, Teilkorrekturen (Frist, Warteanzeige) integriert; ursprüngliche Fehlermeldung unbestätigt. Kein neuer Produktpatch auf Verdacht. Bei erneutem beobachtetem Fall konkrete Ausgangsversion/Architektur/Kanal, Zeitpunkte SaveACK/Manifest/Download/Hash/Installerübergabe und redigierte Fehler-/Exitinformationen abgleichen; Native-Abnahme nur in ausdrücklich freigegebener isolierter Umgebung, Benutzerbuch vor/nach unverändert, kein erneuter Alltags-PC-Updateversuch. Separate #647 Signaturabnahme und #884 Paketabnahme nicht doppeln. Bei tatsächlichem neuen Quellbefund geeigneten reproduzierbaren Patch liefern.

## Inventur-Nachtrag

[#925](https://github.com/maik3531/Magnolie-Organizer/issues/925#issuecomment-7452680280) neu; P1 (mögliche SQLite-Sperrverletzung, Datenintegrität/Stabilität), durch Codex reserviert. POSIX-Sperrmechanismus im lokalen Fixture laut Issue belegt, Zusammenhang zum nativen SQLITE_IOERR_SHORT_READ noch offen; keine beobachtete Nutzerdatenbeschädigung behaupten. Nicht parallel implementieren. #924 separater Windows-Befund, vor Arbeit #914/#924 frisch lesen. Keine eigene Issue-Schließung, keine Produkt-main-Änderung, kein Release.

## Nachtrag am Laufende

#925 inzwischen durch Codex geschlossen (06.12.2026 06:35:03 UTC): [Abschlussbericht](https://github.com/maik3531/Magnolie-Organizer/issues/925#issuecomment-7453076156), dort 115 gezielte Quelltests und nativer Einstellungs-/Rechteablauf ohne SQLite-Lesefehler berichtet. Kandidat a7178ff431515bdd1c47fc19a2fdbcc57ff6c6ed öffentlich nicht abrufbar (HTTP 422); main weiterhin ae9d8123. Ordnerauswahl und weitere native Medienkette #914 offen. Keine eigene Übernahme-/Native-Abnahme. Offenbestand bei Laufende wieder 93. #571-Kommentar https://github.com/maik3531/Magnolie-Organizer/issues/571#issuecomment-7453074438 rückgelesen.
