# #1411 – Einzeldatei vom Desktop an Magnolie Notes

Prüfstand vom 01.01.2027 auf `work/1411-file-receive-20270101`. Ausgangspunkt ist [main ff0e0eb6](https://github.com/maik3531/Magnolie-Organizer/commit/ff0e0eb622c9236e580f2804b07b19f26b386679). Alle Nutzdaten sind synthetisch. Kein Paket wurde freigegeben.

## Installierte Programme

[Prüfskript für beide Systeme](https://github.com/maik3531/Magnolie-Organizer/blob/021257044872c4e3d884b58c44ca744bd42946d5/.github/workflows/1411-senders.yml) · [Testcommit](https://github.com/maik3531/Magnolie-Organizer/commit/021257044872c4e3d884b58c44ca744bd42946d5) · [offizielle Pakete 2.0.34](https://github.com/maik3531/Magnolie-Organizer/releases/tag/v2.0.34).

| Plattform | Tatsächlich ausgeführt | Ergebnis |
| --- | --- | --- |
| [Ubuntu 24.04](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53116274739/job/164481175437) | DEB geprüft und installiert, Desktop-Einträge geprüft, unter Xvfb und D-Bus das installierte Programm mit dem Pfad zu `synthetic.txt` gestartet. Inhalt sind die vier ASCII-Zeichen `1411`. | `Exec=magnolie-organizer`, einzige Zusatzaktion `StartDebug`. Der Dateipfad wird als unbekannte Option verworfen. Rückgabecode 2. |
| [Windows Server 2025](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53116274739/job/164481175758) | Setup und Quellarchiv geprüft, Setup im frischen Profil installiert. SendTo und ausgewählte Explorer-Schlüssel verglichen, EXE mit der gleichen Datei gestartet. | 49 Einträge vorher und nachher. Kein neuer Magnolie-Sendeeintrag. Der Prozess zeigt die Ersteinrichtung. |

Auszüge aus den Actions-Protokollen

```text
app.deb: OK
Version: 2.0.34
file argument exit=2
Unbekannte Option: /home/runner/work/_temp/probe/synthetic.txt

Shell entries before=49 after=49
File argument exit=False window=Set up Magnolie Organizer
```

Geprüfte SHA-256-Werte

```text
b328140b4fee65aebc51d9d63e7b599d0d15db668953d3958845b28174b55895  Magnolie-Organizer-Windows-2.0.34-Setup-x64.exe
a96268e13dbaf615493dca0626d5103d13369a93403f94bd92710c00f6ad4369  Magnolie-Organizer-Windows-2.0.34-Source.zip
1599b4aa52931bce2ae6b79b4464d4175a7144da8c38af2d66217a2e08ab8bd3  magnolie-organizer_2.0.34_all.deb
```

Ein Dateimanager-Menüklick mit einem bereits eingerichteten, gekoppelten Telefon war so nicht ausführbar. Das Ergebnis gilt für diese Pakete und Aufrufe. Im geprüften Quellstand ist kein regulärer Einzeldatei-Einstieg des Dateimanagers nachgewiesen. Ein geeigneter 2.0.35-Kandidat mit diesem Einstieg stand nicht zur Verfügung. Albumversand über `file_transfer.media_offer` und KDE Connect sind eigene Wege. Die Ursache des ursprünglichen Dialogs bleibt offen.

## Eingrenzung und Korrektur

Die [Ausgangsdiagnose](https://github.com/maik3531/Magnolie-Organizer/issues/1411#issuecomment-8277370024) zeigte am echten Dispatcher mit einer verschlüsselten lokalen Testverbindung zweimal `rejected / unsupported`. Im Test war die eigene Kopplung vorgegeben, eine Dateifreigabe war nicht ausgehandelt.

Der Patch behandelt `file_transfer.offer` vor dem allgemeinen Auffangzweig. Eine gültige eigene Einzelkopplung, die ursprüngliche WLAN-Sitzung, die bestehende positive Dateifreigabe und ein entsperrtes Gerät sind Voraussetzungen. Ohne passende Freigabe endet der Dispatcher-Test jetzt zweimal mit `rejected / not_granted`. Die Verbindung für die Dateisteuerung wird im Ausgangsstand über die Medienlaufzeit bereitgestellt. Der Patch erteilt keine Freigabe aus einem Angebot und startet keinen Albumabgleich. Für einen unabhängigen Einzelversand müssen beide Programme die positive Dateisteuerung auch ohne Albumaktivierung bereitstellen.

Bei vorhandener Freigabe bietet Notes Annehmen und Ablehnen über Benachrichtigung oder Vordergrunddialog an. Fehlende Benachrichtigungsrechte werden im Hintergrund per Hinweis gemeldet. Die Bestätigung der Annahme folgt erst nach erfolgreicher Zielwahl und Öffnen eines leeren regulären lokalen Dokuments. Pro Anfrage ist ein Block offen. Nach Prüfung von Größe und Gesamt-SHA-256 folgen Synchronisieren, Schließen, unabhängiges Rücklesen und ein verschlüsselt gespeicherter, rückgelesener Beleg. Erst danach sendet Notes `file_transfer.saved`. Die Anzeige beim Sender darf weder ein allgemeines ACK noch `accept` als Speichererfolg werten.

Bei Abbruch oder Fehler kann ein vom Nutzer angelegtes leeres oder unvollständiges Dokument zurückbleiben. Es wird nicht automatisch gelöscht. Die App behält keine dauerhafte URI-Berechtigung. Die Ablage der lokalen Belege ist auf 4096 Einträge begrenzt. Vor einer Übernahme Aufbewahrung und Verhalten bei Erreichen der Grenze prüfen.

## Regressionen und Gegenprüfung

[Quell- und Teststand a4c1cc6d](https://github.com/maik3531/Magnolie-Organizer/commit/a4c1cc6d39b28c38f106a0bf219ce91bb53cd5e5) · [Workflow](https://github.com/maik3531/Magnolie-Organizer/blob/a4c1cc6d39b28c38f106a0bf219ce91bb53cd5e5/.github/workflows/notes-1411-diagnose.yml) · [Android und Linux](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53117706237/job/164485662583) · [Windows](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53117706237/job/164487198867).

- Gradle `:app:testReleaseUnitTest` mit JDK 21, `-PmagnolieFdroid=true`, gezielte Auswahl. 36 unterschiedliche Testfälle bestanden, 0 Fehler, 0 übersprungen. 21 bestehende Dateisteuerungstests, vier Angebotstests, ein Dispatcher-Test, fünf Empfangstests und fünf UI-Tests. Robolectric API 35 für UI und Dispatcher. Kein vollständiger App-Testlauf.
- Die UI-Tests prüfen die Benachrichtigungsaktionen, den Aufruf von `ACTION_CREATE_DOCUMENT`, Abbruch, Gerätesperre, fehlende Benachrichtigungsrechte und den Vordergrunddialog. Die Empfangstests decken leere Dateien, zwei Blöcke, Ablauf beider Uhren, Sperre, fremde Verbindung, falsche Zielbindung, Wechsel der Sitzung, Widerruf sowie Fehler beim Öffnen, Senden, Rücklesen und Belegen ab. Ein korrekter Blockhash bei falschem Gesamthash führt zu keinem `saved`.
- Zehn Linux-Regressionen bestanden. Die Python- und C#-Module haben zusätzlich dieselben fünf Nachrichten verarbeitet und den Bezug von Angebot, Annahme, beiden Blockanfragen und vollständigem Speicherbeleg geprüft.
- [Actions-ZIP](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53117706237/artifacts/18393092557) mit JUnit-XML, Linux-Protokoll und synthetischem Nachrichtensatz. Aufbewahrung 30 Tage. Archiv-SHA-256 `8bb7ad089e100d182f590eee67453fe526983ffd66571b5979119c514f7b598f`.

Dauerhafte Protokollauszüge einschließlich der SHA-256-Werte der JUnit-Dateien

```text
test_acceptance_precedes_any_bytes (__main__.FileEvidence.test_acceptance_precedes_any_bytes) ... ok
test_bytes_and_visible_file_are_not_yet_a_receipt (__main__.FileEvidence.test_bytes_and_visible_file_are_not_yet_a_receipt) ... ok
test_cancelled_operation_does_not_confirm (__main__.FileEvidence.test_cancelled_operation_does_not_confirm) ... ok
test_changed_binding_blocks_chunk (__main__.FileEvidence.test_changed_binding_blocks_chunk) ... ok
test_changed_destination_blocks_confirmation_even_after_save (__main__.FileEvidence.test_changed_destination_blocks_confirmation_even_after_save) ... ok
test_generic_reply_cannot_replace_either_file_message (__main__.FileEvidence.test_generic_reply_cannot_replace_either_file_message) ... ok
test_invalid_or_expired_receipt_is_not_success (__main__.FileEvidence.test_invalid_or_expired_receipt_is_not_success) ... ok
test_linux_routes_offer_rejection_separately_from_file_replies (__main__.FileEvidence.test_linux_routes_offer_rejection_separately_from_file_replies) ... ok
test_offer_deadline_is_exclusive (__main__.FileEvidence.test_offer_deadline_is_exclusive) ... ok
test_withdrawn_binding_blocks_acceptance (__main__.FileEvidence.test_withdrawn_binding_blocks_acceptance) ... ok
PhoneWebcamWerkDispatchTest > genericOfferWithoutNegotiatedFileControlNeverGrantsAccess PASSED
SingleFileReceiveTest > earlyReplyAndTransportOrAuthorityChangesLeaveNoSuccess PASSED
SingleFileReceiveTest > validChunkHashesCannotReplaceWholeFileVerification PASSED
SingleFileReceiveTest > declineCancelExpirationAndMissingNotificationNeverAccept PASSED
SingleFileReceiveTest > emptyFileStillRequiresReadback PASSED
SingleFileReceiveTest > exactTwoChunkReceiptAfterSelectionAndReadback PASSED
SingleFileUiTest > acceptActionOpensSystemPickerAndCancelDoesNotAdmitData PASSED
SingleFileUiTest > declineFromNotificationIsFinalAndBoundToOneOffer PASSED
SingleFileUiTest > lockedDeviceDoesNotShowOrGrant PASSED
SingleFileUiTest > noNotificationPermissionDeclinesWithVisibleReason PASSED
SingleFileUiTest > foregroundDialogWorksEvenWithNotificationsDenied PASSED
TEST-io.gitlab.maik3531.magnolienotes.telefon.DeviceFileControlTest.xml 21 d5be0b0cede8f3b92a77b45e87eafd5ee34375e8dc2b5835307180752ea2f063
TEST-io.gitlab.maik3531.magnolienotes.telefon.SingleFileReceiveTest.xml 5 4fdec228a1506d147a1c3761aac1e4dbeef419e177d1155e34b06ff28c671070
TEST-io.gitlab.maik3531.magnolienotes.telefon.PhoneWebcamWerkDispatchTest.xml 1 84ae842efb17eaa0e46babcd4a5d0eba9aad02ce5df4b6a5da6d2e2dd0a157ac
TEST-io.gitlab.maik3531.magnolienotes.telefon.SingleFileUiTest.xml 5 e0696977c63fce7e55365572e3baeb2e94889a3b3cb83aad28b88a00dc7650cb
TEST-io.gitlab.maik3531.magnolienotes.telefon.DeviceFileOfferEnvelopeTest.xml 4 e93876b8cb0a0e66ff3fb0a5c85e42a543b56f9b2fe05518536e27c7341cc130
PASS 36 unique cases, no errors, failures or skips
PASS Linux: regenerated offer, acceptance, two requests, complete saved receipt, 65540 bytes
PASS Windows: regenerated offer, acceptance, two requests, complete saved receipt, 65540 bytes
```

Die ersten beiden Android-Bauversuche scheiterten an `O_DIRECTORY` und dem Namen einer Robolectric-Methode. Der obige Lauf enthält beide Korrekturen.

## Zusätzlicher Datentest mit getrennten Prozessen

[Notes-Test](https://github.com/maik3531/Magnolie-Organizer/blob/a7baa3ed6006a9c7c1f1ff709f801708ef64d3db/pruefungen/1411/DesktopPipe1411Test.kt) · [Python-Gegenstelle](https://github.com/maik3531/Magnolie-Organizer/blob/a7baa3ed6006a9c7c1f1ff709f801708ef64d3db/pruefungen/1411/peer.py) · [C#-Gegenstelle](https://github.com/maik3531/Magnolie-Organizer/blob/a7baa3ed6006a9c7c1f1ff709f801708ef64d3db/pruefungen/1411/peer.cs).

Jede Gegenstelle legt eine temporäre Datei mit 65.540 synthetischen Bytes an. Sie kontrolliert deren SHA-256 gegen das Testmanifest, erstellt mit der jeweiligen Organizer-Implementierung ein neues Angebot und wartet auf die Notes-Annahme. Nach dem Prüfsummenvergleich liest die Gegenstelle jeden Block für die Übertragung erst auf Anforderung aus der Datei. Er erstellt die Antwortkörper selbst. Die Kotlin-Empfangslogik verarbeitet die Antworten auf ihre eigenen Anfragen und sendet den Speicherbeleg. Das Testziel prüft den vollständigen Inhalt im Arbeitsspeicher. Die Gegenstelle prüft den Beleg mit den jeweiligen Organizer-Modulen. Die feste Testzeit und die vorgegebene Freigabe sind keine Messung der Laufzeit oder der realen Paarung.

Die Prozesse verwenden Standardeingabe und -ausgabe. Das sind Testsender mit regulären Protokollmodulen. Der reguläre Dateimanager, WLAN-Transport, ein echter Android-Dokumentanbieter und der Android-Keystore liegen außerhalb dieses Datentests.

Erwarteter Datei-SHA-256 `7c703bc604f4cccf8bbf1fef906be1fee195dcf492f8137b717d16fa0c2f9f75`. Blockgrößen 65.536 und 4 Byte.

Der [synthetische Nachrichtensatz](synthetic.json) aus dem separaten Windows-Protokollabgleich oben bleibt samt abschließendem Zeilenumbruch unter SHA-256 `752bf1369313f34b68937f1086e6e632c60ee0597775d8d16be243fd12d77222` verfügbar. Er enthält das Angebot, die Annahme, beide Anfragen und die Speicherbestätigung. Bei einem lokalen Probelauf des Python-Testsenders mit diesen Nachrichten wurde die Angebots-ID der Annahme an das neue Angebot angepasst. Beide Blöcke stimmten byteweise mit der Vorlage überein. Ergebnis `SAVED 65540`.

[Linux](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53118765980/job/164489004140) · [Testcommit](https://github.com/maik3531/Magnolie-Organizer/commit/123ca43e3c8df2bda4670b8569718079e1e11fd1)

```text
DesktopPipe1411Test > desktopBytesToNotes PASSED
<testcase name="desktopBytesToNotes" classname="io.gitlab.maik3531.magnolienotes.telefon.DesktopPipe1411Test" time="0.472"/>
PASS 1411 desktop to Notes, 65540 bytes, 2 requests, saved, SHA-256 7c703bc604f4cccf8bbf1fef906be1fee195dcf492f8137b717d16fa0c2f9f75
```

[Windows](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53118263071/job/164487404679) · [Testcommit](https://github.com/maik3531/Magnolie-Organizer/commit/f62449a889d9cc0b2795cc02ad612481bbadf2fc)

```text
DesktopPipe1411Test > desktopBytesToNotes PASSED
<testcase name="desktopBytesToNotes" classname="io.gitlab.maik3531.magnolienotes.telefon.DesktopPipe1411Test" time="2.219"/>
PASS 1411 desktop to Notes, 65540 bytes, 2 requests, saved, SHA-256 7c703bc604f4cccf8bbf1fef906be1fee195dcf492f8137b717d16fa0c2f9f75
```

Der erste [Datentest](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53117869330) erreichte die Übertragung nicht. Maven lieferte HTTP 429. Unter Windows fehlte eine bestätigte AAPT2-JAR für Gradle. Der erfolgreiche Windows-Job nutzt AAPT2 aus dem installierten Android-SDK. Das probeweise Auslassen des ungenutzten Robolectric-Nativarchivs im [Linux-Testjob](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53118350525/job/164487689208) widersprach der fixierten Abhängigkeitsliste. Der erfolgreiche Linux-Job nutzt wieder die vollständige Liste. Die Abhängigkeitsprüfung blieb eingeschaltet.

## Patch für Codex

[Eigenständiger Android-Patch mit Regressionstests](https://github.com/maik3531/Magnolie-Organizer/blob/21c632b038283aafc3576268279898e9c080fcbf/patches/1411/magnolie-1411-android.patch) · [Prüfcommit](https://github.com/maik3531/Magnolie-Organizer/commit/21c632b038283aafc3576268279898e9c080fcbf) · [Prüflauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53118448639/job/164488001587)

SHA-256 `361441e3453df4cb768d5e64c296744c64da6025d1f6e627d1d26fcbc069cb1b`

Der Patch enthält nur `magnolie-notes`. Er enthält bereits die geänderte Variante des früheren Dispatcher-Tests. Auf die unveränderte Ausgangsbasis anwenden, ohne vorher den Diagnosepatch einzuspielen. Die beiden Desktop-Prüfprogramme und Actions-Workflows bleiben im Testzweig. Das Prüfskript hat die SHA-256, `git diff --check`, `git apply --cached --check --whitespace=error`, die Anwendung im separaten Index und den vollständigen Vergleich mit dem geprüften Notes-Baum ausgeführt.

```text
patches/1411/magnolie-1411-android.patch: OK
PASS: 30 files. Exact Notes tree 77553295ae95f2bd586c6266e68c8f7fd035628d
PASS: 20 XML catalogs, five keys and two format arguments each
```

## Offene Abnahme

1. Im Integrationsstand mit Dateimanager-Einstieg eine eigene Einzelkopplung über WLAN verwenden. Unter Linux direkt aus dem Dateimanager und unter Windows aus dem Explorer mit einer synthetischen Datei starten. Zwischen beiden Wegen die Sitzungen trennen.
2. Getrennt feststellen, ob die Dateisteuerung bereit ist, welche Art Angebot mit welcher ID gesendet wird und ob eine Ablehnung, ein `accept` oder später ein `saved` eintrifft. Die Endpunkte müssen die Freigabe für Einzeldateien ohne vorherigen Albumauftrag aushandeln. Die Antwort muss zum ursprünglichen Angebot und zum aktuellen Ziel passen. Keine Pfade oder Nutzdaten protokollieren.
3. Am Gerät ohne geöffnetes Notes die Benachrichtigung prüfen. Ohne Benachrichtigungsrecht den Hinweis und anschließend den Vordergrundweg prüfen. Ablehnen, Wegwischen, Zielwahlabbruch, Sperre, Fristablauf, Trennen und Wiederverbinden getrennt prüfen. Aus einem alten Vorgang dürfen keine neuen Anfragen oder Speicherbestätigungen folgen.
4. Über den Systemdialog einen neuen lokalen Speicherort wählen, ein nicht leeres Ziel und einen ungeeigneten Provider gesondert prüfen. Auf einem Gerät Schreibvorgang, Schließen, Rücklesen und Beleg unter dem vorhandenen Android-Schlüssel prüfen. Bei Fehler kein Erfolg. Unabhängig vom Programm Dateigröße und SHA-256 vergleichen. Die Senderanzeige muss Bereitschaft, Annahme und tatsächliche Speicherbestätigung unterscheiden.

Die Protokolltests ersetzen diese Abnahme nicht. Weder Datenverlust noch ein erfolgreicher regulärer Versand wurde aus der ursprünglichen Meldung abgeleitet. Issue offen lassen. Kein Main-Merge und keine Veröffentlichung.
