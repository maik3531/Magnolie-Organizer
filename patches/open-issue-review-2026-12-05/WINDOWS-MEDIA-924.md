# #924 – Windows: persönliche Freigaben und ursprünglicher Medienleser (06.12.2026)

## Prüfstand / Koordination
- Aktueller main `9655e347355384fc30429ccccb41bded9f43ddbd`; v2.0.34 @ `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b` (05.12.2026 10:18:36 UTC). Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 (Mac-DMGs nicht notarisiert laut Assetnamen). Direkte Notes 1.0.22 unter v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a (05.12.2026 03:45:16 UTC). Aktuelle GitHub-Release-, Asset- und Tagmetadaten geprüft; keine Paketbytes. Store 2.0.34.0 laut #113/7446985493; Live-Webabruf fehlgeschlagen. F-Droid-Katalog 1.0.21, Suchstand drei Wochen alt, Play nicht bestätigt.
- #924 offen, beim zweiten Lesen keine Kommentare und kein aktiver eigener Implementierungsvermerk; Timeline verweist auf #914. Issuesuche nach personal_deletions_sync: #924 und #914, keine offenen PRs. #914 native Linux/Notes-Arbeit nicht doppeln. Der genaue in #924 genannte Direct-Pin 1db2138daf0fc528d693de877e0d83c48000b5fe war für die Datei nicht abrufbar (404); keine Behauptung über Paketbytes oder Store-Build.
- 94 offene Issues, zweite Seite leer, #928 neu offen und durch Codex reserviert. #926 und #927 fremd abgeschlossen; #927 Quellübernahme auf öffentlichem main sichtbar, #926 nur privater Kandidat laut Kommentar.

## Tatsächlich gelesene Windows-Quellblobs
| Pfad relativ zu magnolie-organizer-windows | v2.0.34 | main |
|---|---|---|
| DeviceFileConnectionMetadata.cs | 86cd2126ffe9f1980669848efd332200f6440fbb | 86cd2126ffe9f1980669848efd332200f6440fbb |
| DeviceFileConnectionSharedSettings.cs | 7259ca94a461e0885691aa7137905104f6efb5cc | 7259ca94a461e0885691aa7137905104f6efb5cc |
| TelefonProtocolContract.cs | 791c1b5fd3110f78cb33782faef203c6601032c5 | 0cf3194fdae76a2f16c40c04ea7f0a648de95630 |
| tests/DeviceFileConnectionMetadataTests.cs | 3d7f36a0fddc20fa7e2eb08272ba3fb24381c472 | 3d7f36a0fddc20fa7e2eb08272ba3fb24381c472 |
| tests/DeviceFileOriginalImagesTests.cs | 0be438962b7a5c028f6f7c126498abfaa6054202 | 0be438962b7a5c028f6f7c126498abfaa6054202 |
| tests/MediaSyncSettingsTests.cs | 7c0ca38aeee75ef85d8a6e8bdb40af5574fc5a23 | 7c0ca38aeee75ef85d8a6e8bdb40af5574fc5a23 |
| tests/NotesOriginalNativeSessionTests.cs | 1fd2a026bf8270431a8b656651d9c50102db4642 | 1fd2a026bf8270431a8b656651d9c50102db4642 |

## Statischer Kontrollflussnachweis – kein ausgeführter C#-Lauf
Je Pin 12 automatisierte Textbedingungen an vier vollständigen Dateien erfüllt: gesamter Grant-Vergleich; monotone Revision; ursprünglicher Reader; Retirement bei Nichtäquivalenz; Retirement-Lifetime; Invalidation von Medien-ACKs und Datenkanal; exakter persistierter Grant-Abgleich; fehlgeschlagene ACKs; Abhängigkeit der privaten Medieneinstellungen von der etablierten Unterstützung; exakte boolesche Grant-Schema-Prüfung; drei persönliche Grants; vorhandene Secure-ACK-/Replay-/Withdrawal-Testmethoden. Die übrigen drei Testdateien wurden ebenfalls vollständig abgerufen und Blob-IDs verglichen.

Quellkette:
1. DeviceFileConnectionMetadata.cs:213–220: EquivalentFileMetadata vergleicht bei grants.update trotz höherer Revision den vollständigen grants-JSON-Wert. Bei einer echten Änderung ausschließlich von personal_deletions_sync (entsprechend notes/tasks) ist DeepEquals false. Das ist eine statische Folgerung, kein C#-Reproduktionslauf.
2. Zeilen 223–259: bei etabliertem originalem WLAN-Medienleser wird previous nicht gesetzt; RetireNativeMediaSupport entfernt den alten Support und InvalidateNativeFileMetadataAuthority verwirft Quittungen und schließt native Quellen-/Datenwege. Zeilen 38–46: mediaSupportRetired sperrt NativeMediaSupportLifetime. Zeilen 143 ff.: derselbe Reader beginnt bei bereits gesetzter mediaSupportId keinen neuen Hello. Der erfolgreiche spätere normale Grant-ACK allein hebt Retirement nicht auf.
3. DeviceFileConnectionSharedSettings.cs:24–47: PrivateMediaSettingsReady hängt von NativeMediaSupportEstablished ab. Damit ist der in #914 tatsächlich beobachtete Mechanismus für Windows im veröffentlichten Tag und aktuellen main als Quellpfad plausibel und unverändert.
4. Nicht lockern: exakte Persistenz-/ACK-Bindung FileMetadataMatches (273–275), CompleteFileMetadataReceipt (297 ff.), InvalidateFailedEquivalentMetadata (320 ff.), FileMetadataMatchesCurrentOrEquivalent (333 ff.), Schlussprüfung (368–372), Paarungs-/Schlüssel-/Restore-/Gerätebindung. Kein pauschales Ignorieren aller Grants oder Revisionen.

## Enger nächster Reproduktionsschritt
Zunächst tatsächliche C#-Regression am originalen ausgehandelten WLAN-Reader, nicht nur Fixture.SeedAsync: die gewöhnliche Fixture in DeviceFileConnectionMetadataTests aktiviert NativeMediaSupport nicht und testet deshalb das preserveOriginal-Verhalten nicht. Vorher echte bidirektionale media_support.hello-ACKs sowie übereinstimmende Medien-Quittungen; dann nur jeweils einen der drei persönlichen Grants umschalten, gültige monotone Revision und tatsächlichen sicheren ACK senden. Vor/nach jeweils gleicher Reader, beide Medieneinstellungen, Foto/Video-Zugriff und bestätigter Zustand prüfen. Negative Gegenproben: identische Revision/Replay, abgelehnter oder fehlgeschlagener ACK, andere Grants und Capability-Änderung, echter Medienwiderruf, Remote-Own-Device false, Pairing-/Key-/Restorewechsel, Disconnect und Direct-END-Recovery. Erst mit Rot-Nachweis einen eng begrenzten Vergleich ausschließlich der drei unabhängigen persönlichen booleschen Grants vorschlagen, die vollständige Schema-/Persistenz-/ACK-Prüfung unverändert lassen. Keine zusätzliche Freigabe und kein neues Protokoll.

Blocker: lokales git ls-remote endet mit DNS-Fehler, dotnet/csc/mono nicht vorhanden. Keine C#-Regression, kein Windows-/Notes-Gerätelauf, keine Produktkorrektur auf Verdacht. Die vorhandene Windows-CI würde beim Push von Produktdateien auch einen umfangreichen Paketbuild starten; keine neue CI oder parallele Paketerzeugung ausgelöst. Quellprüfung beendet, keine Implementierungsreservierung. #914 meldet inzwischen native Linux→Notes-Originale und automatische WLAN-Rückkehr (7453318271), keine eigene Reproduktion und keine Freigabe. Windows separat offen.
