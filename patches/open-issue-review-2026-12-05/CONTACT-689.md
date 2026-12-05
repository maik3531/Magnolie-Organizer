# #689 – Windows-Kontaktautomatik: Aktualitätsprüfung 05.12.2026

## Basis und Koordination

- Windows 2.0.34, v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, veröffentlicht 10:18:36 UTC. Main 76c02c0dd4c39349ec91c97dc566b9318927b698. Release- und Tag-/Assetmetadaten, keine Paketbyteprüfung.
- #689-Text und Timeline gelesen; vor Kommentar keine Kommentare. #681/#688/#619 samt Abschlussbelegen geprüft; #276 verwandt, nicht erneut bearbeiten. Offene PRs 0 beim Abruf. Suchendpunkt mit URL-Variante lieferte HTTP 400; dokumentierte Vorgänger direkt gelesen, keine umfassende neue Suchabdeckung behaupten.
- #113 jüngste Kommentare: MSIX 2.0.34.0 laut Codex validiert, Zertifizierung läuft; noch keine öffentliche Store-Freigabe. Notes 1.0.22 unter v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a; Mac/Tablet 1.0.1 unter v2.0.34. F-Droid nicht separat geprüft.

## #688 (1ad8f8284eb4687a9b176516e5500da622c947ee)

Drei von fünf betroffenen Dateien blobidentisch zu historischem Fix, Release und main:

| Datei | Blob |
|---|---|
| BridgeDispatcher.ContactSources.cs | a19c49736922a2109b0cf812520a9daec8da9d72 |
| ContactSourceAutomation.cs | 8ddfb20cb0ef5c97590b3d5e310d49ad6a0cfa7b |
| tests/ContactSourceUpdateRunTests.cs | 9e22d6403b6b072aa6b39607d7c5685dfcc4af7f |

BridgeDispatcher.cs historisch 387e9366b5fff809acc2ff32577de3fb10c99b3d, Release 90176f1c06d53db5d32e7c4a90b02f84ed1bef22, main 6eb734b484afc101a58a8e6397e12dc1ead77926. Der ACK-Block ist auf allen drei Pins textidentisch: PrepareOriginalContactSaveAcknowledgement vor App.gespeichert; Completion nach ACK und Mutation-Gate-Freigabe. Vier ack-immediate-setup/cancel/revoke/new-save Fälle in der unveränderten Testdatei vorhanden. PersonalActorNativeSaveHost.cs historisch 61cb85271e1c6343b338a3f874d122c9975f7f0e, Release 6e68ce5057f23b27a412b1748f26957332a7a829, main d4d38bea25362a8c18cdb6de717b96c37e18ee2f; keine identische Gesamtharness behaupten. Keine neue Laufzeitausführung.

## #619 (c063b2de7b7f342692240f82458316d1e719e74a)

Fünf der neun betroffenen Dateien blobidentisch auf historischem Fix, Release und main:

| Datei | Blob |
|---|---|
| contracts/contact-original-return.md | 406a4c26ff5206cf50bc7f68930a88b0caeb2666 |
| ContactSourceExactProtection.cs | 5ffcfc3d0f6107fb5c14e45e9cee4d0b4068c3dc |
| ContactSourcePrimaryBook.cs | e50a19e5b7d42b48fe0150a5fa3f6941b694554a |
| GesamtarchivService.cs | 9fe2320a3891b1623291a39af4b676f879507420 |
| tests/ContactSourceExactProtectionTests.cs | 6f390cdd36a5649d503ec46f1d205418020d320c |

BridgeDispatcher.ContactSources, RecoveryJournal und UpdateRunTests sind gegenüber #619 weiterentwickelt, aber je Release/main identisch; CoreTests.csproj zwischen den drei Pins unterschiedlich. Tatsächlicher Bridgepfad bindet NativeActorBook, NativeActorSavedBook, PrimaryBook.Capture, ContactSourceExactProtection.Protect mit tatsächlichem Verschlüsselungszustand und bestehendem RecoveryJournal. Kein Altpatch zurückrollen.

## Monitor und Grenzen

Der auf beiden Pins identische Bridgequelltext enthält StartOriginalContactMonitor mit 15-s-Intervall, CompareExchange für einzelne Probe, HasCurrentIntent, Stop/Dispose, ProbeAsync, Defaultverbindungsprofil-WLAN-Prüfung. Das ist kein Zeit-/Lifecycle-/WLAN-Abnahmetest. ContactSourcePrivateFiles unterscheidet sich (Release enthält zusätzliche MediaBookReceipt-Layoutvariante); keine Gleichsetzung ganzer Schlüsselpfade. Native DPAPI-/ACL-/Account-/WLAN- und tatsächliche If-Match/Readback/ResultSaveACK-Paketkette mit genauem Originalbuchzeugnis weiterhin offen. Historische private Resultate aus #681/#688 nur laut deren Kommentaren, nicht neu ausgeführt. Spezifische Freigabepausen erhalten, keine Installation, keine persönlichen Daten, keine Schlüssel-/Konten-/Berechtigungsänderungen. Kein neuer Produktpatch: vorhandene Fixes im geprüften Umfang nicht doppeln. Issue nicht schließen.

[Direkte Fachissue-Übergabe](https://github.com/maik3531/Magnolie-Organizer/issues/689#issuecomment-7444920699). [Aktueller Bridgequelltext](https://github.com/maik3531/Magnolie-Organizer/blob/76c02c0dd4c39349ec91c97dc566b9318927b698/magnolie-organizer-windows/BridgeDispatcher.ContactSources.cs). [#688-Abschluss](https://github.com/maik3531/Magnolie-Organizer/issues/688#issuecomment-6922876291) · [#619-Abschluss](https://github.com/maik3531/Magnolie-Organizer/issues/619#issuecomment-6891618387) · [#681-Nachfolger](https://github.com/maik3531/Magnolie-Organizer/issues/681#issuecomment-6923024990).
