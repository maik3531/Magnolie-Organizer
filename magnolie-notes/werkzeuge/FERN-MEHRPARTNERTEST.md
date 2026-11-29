# Notes: Mehrpartner-Test für den Fernabgleich (#849)

## Zweck und Prüfgrenze

`FernMehrpartnerTest` prüft den expliziten Einzelabgleich im Magnolienbaum mit
mehreren gespeicherten Partnern. Die Empfänger ergeben sich aus den vorhandenen
Freigaben des ausgewählten Eintrags und den noch gültigen Verfügbarkeitsbelegen.
Die aktive Rechnerauswahl der Telefon-Kopfzeile ist ein anderer Ablauf.

Die Suite verwendet den regulären `Baumwerk`, `WlanTransport`, `Versand` und
`Server.behandeln`. Probe, neuer FS1-Handshake, verschlüsselter Inhalt und
authentisierte Empfangsquittung laufen über echte TCP/HTTP-Verbindungen auf
`127.0.0.1` mit dynamisch vergebenen Ports. Jede Gegenstelle hat ihre eigene
synthetische Schlüsselidentität. Der Onlinezustand von Android wird durch
Robolectric kontrolliert; der Versandtransport und seine Prüfung unmittelbar
vor dem Schreiben werden nicht ersetzt.

Der Testempfänger zeichnet authentisierte Inhalte und Transportkennungen auf.
Er verwendet den produktiven FS1-Reader, bildet aber keinen Organizer-Buchsave
ab. Das Ergebnis ist ein Hostnachweis für Protokoll, Empfängertrennung und
Postfachverhalten. Es ist keine Abnahme von öffentlichem Internet, Mobilfunk,
Router/VPN, physischem Bluetooth oder der installierten Android-Oberfläche.

## Ausführung

Aus dem Verzeichnis `magnolie-notes` mit der im Repository festgelegten
Werkzeugkette und vollständig vorbereiteten Abhängigkeiten:

```sh
./gradlew --offline --no-daemon --dependency-verification strict \
  -PmagnolieFdroid=true :app:testReleaseUnitTest --rerun \
  --tests '*.FernMehrpartnerTest' \
  --tests '*.FernAbgleichTest' \
  --tests '*.FernAbgleichReihenfolgeTest'
```

`-PmagnolieFdroid=true` hält diese Hostprüfung unabhängig vom privaten
Produktionssignierschlüssel. Der Befehl fordert weder APK-Bau noch Installation
an. Fehlende Abhängigkeiten müssen vor dem Offline-Lauf gemäß dem bestehenden
Bauablauf vorbereitet werden; Prüfungen nicht überspringen und keine
Abhängigkeitsprüfung abschalten.

Die neue Klasse gehört zum normalen Release-Unit-Testlauf. Sie benötigt weder
`magnolieCrossTests` noch einen extern gestarteten Organizer. Der vorhandene
Gradle-Abschlusswächter lässt leere oder übersprungene Testläufe fehlschlagen.
JUnit-Ergebnisse liegen unter `app/build/test-results/testReleaseUnitTest/`.
`--rerun` erzwingt eine neue Ausführung dieses Testtasks, ohne die unveränderte
Produktkompilierung ebenfalls neu anzufordern.

## Fälle

| Testmethode | Nachgewiesenes Verhalten |
| --- | --- |
| `timedOutEarlyPeersDoNotStarveTheLaterAuthenticatedPeer` | Ein tatsächlich geschlossener Endpunkt und sechs nicht antwortende HTTP-Partner vor einem erreichbaren Ziel. Das reale Rundenbudget greift; die nächste Runde setzt nach der zuletzt versuchten Identität fort. Kein früher langsamer Partner wird vor dem späteren Ziel erneut geprüft. |
| `multipleRealProbesAreContentFreeAndKeepPairingsAndQueuesUnchanged` | Zwei reale authentisierte Probes senden nur Sitzungsanfragen. Gespeicherte Paarungen und Postfach bleiben auch nach erneutem Laden identisch. |
| `successiveNoteAndTaskSelectionsReachOnlyTheirGrantedRecipients` | Eine Notiz für A und eine Aufgabe für B kommen getrennt an. Private Einträge bleiben privat, Freigaben bleiben erhalten, kein Gesamtabgleich wird angefordert. |
| `sharedEntrySendsOncePerAuthorizedPartnerEvenWithDuplicateEvidence` | Ein für A und B freigegebener Eintrag wird trotz doppelter Beweise einmal je Empfänger gesendet. Probe und Versand beider Partner verwenden verschiedene Sitzungskennungen. |
| `missingAttachmentGrantAndLaterRevocationDoNotAuthorizeAnotherPartner` | Eine Notiz benötigt zusätzlich die bereits vorhandene Anhangsfreigabe. Der spätere Entzug der passenden Notizfreigabe erzeugt keine neue Sendung. |
| `oldEvidenceCannotBeReboundToAChangedPartnerWhileItsSiblingStillWorks` | Widerrufenes Vertrauen, fehlende Bestätigung, anderer Schlüssel, Port, Host oder Protokoll sperren A. Der unveränderte B bleibt nutzbar. |
| `expiredEvidenceSkipsOnlyItsPartnerAndARealRefreshRestoresEligibility` | Der gezielt abgelaufene Beleg von A gilt am Ablaufzeitpunkt nicht mehr. B bleibt nutzbar; ein neuer echter Handshake macht A wieder wählbar. |
| `revocationDuringAHandshakeHoldsItsQueueButStillDeliversToB` | Entzug der Eintragsfreigabe nach dem Handshake mit A verhindert dessen Inhaltsrequest. Die Sendung für A bleibt ohne verbrauchten Versuch liegen, B erhält seinen Inhalt. |
| `restoreEpochChangedDuringHandshakeStopsBothOldPartnerPayloads` | Der kontrollierte Wechsel der Buchepoche während des Handshakes sperrt beide alten Sendungen und Beweise. Die Teständerung der Epoche ist kein vollständiger Restore-Abnahmelauf. |
| `selectedSendPreservesBothExistingQueuesAcrossStorageReload` | Der unmittelbare Einzelversand arbeitet nur seine neu angelegten IDs ab. Bestehende Sendungen für A und B einschließlich Fristen, Versuchszählern, Inhalt und Fernbindung bleiben exakt erhalten. |
| `offlineAndRefusedPeerKeepRetryBudgetsSeparateWithoutLanFallback` | Offline entstehen keine Versuche. Ein ausgefallener Fernpartner verzögert nur seine eigene Zeile; B wird zugestellt. Ein erreichbarer LAN-Ersatz mit dem Schlüssel von A erhält keinen Request. |
| `receiptFromAnotherPartnerCannotRemovePendingDataAndRetryIsIdempotent` | Die Quittung für B mit richtigen Sitzungs-/Nachrichtenkennungen, aber dem fremden MAC von A wird nicht anerkannt. Die Sendung für B bleibt erhalten; die Wiederholung mit gleicher Transport-ID und neuer gültiger Quittung bestätigt sie ohne zweite Annahme im Testempfänger. |
| `reachableWrongKeyPeerIsUnavailableWithoutHidingItsValidSibling` | Eine erreichbare Gegenstelle mit falschem Schlüssel erzeugt keinen Verfügbarkeitsbeleg. Der gültige zweite Partner bleibt nutzbar. |

Die bisherigen `FernAbgleichReihenfolgeTest`-Fälle ergänzen den realen
Zeitüberschreitungstest um das 32-Partner-Fenster, 70 gespeicherte Identitäten,
Umsortieren, Entfernen und Abbruch einer nur geplanten Runde. Die 70 Identitäten
dieses bestehenden Reihenfolgetests sind keine 70 Netzwerkgegenstellen.

## Auslegung des Ergebnisses

- `fernEinzelAbgleichen` zählt eingeplante Empfänger. Eine Rückgabe von `2`
  allein beweist keine zwei Zustellungen. Die Suite prüft zusätzlich die
  entschlüsselten Inhalte pro Server und den verbliebenen dauerhaften Postfachstand.
- Der langsame Test verwendet die echten 1.500-ms-Probezeitgrenzen und das
  bestehende Acht-Sekunden-Rundenbudget. Er prüft die Reihenfolge der tatsächlich
  begonnenen Anfragen; eine feste Gesamtlaufzeit wird nicht als Leistungsgarantie
  ausgegeben. Der zusätzliche JUnit-Wächter beendet einen Hänger.
- Der Ablaufbeleg wird für den Grenzfall gezielt auf einen vergangenen Zeitpunkt
  gesetzt. Das ist ein deterministischer Ablauf-/Neuauthentisierungstest, kein
  30-Sekunden-Test auf einem Android-Gerät.
- Alle Gegenstellen, Schlüssel und Dateien gehören ausschließlich zur Suite.
  Die Gegenstellen binden nur Loopback und werden geschlossen und beendet.
  Fehler im Hintergrundthread und ein nicht beendeter Worker lassen den Test
  fehlschlagen. Es werden keine vorhandenen Benutzerdateien gelöscht.

## Verbleibende Abnahme in #849

Der Test ergänzt den bestehenden Issue. Echte Bluetooth-RFCOMM-Verbindungen,
der Bedienablauf beim Wechsel zwischen zwei gespeicherten Rechnerpaarungen,
ein öffentlicher Fernweg über getrennte Netze und die tatsächliche Speicherung
beim jeweiligen Organizer bleiben getrennte Abnahmen. Die transportübergreifende
Automatik wird weiterhin in #128 bearbeitet.

## Geprüfter Stand vom 29. November 2026

Auf Main-Basis `f3159761264638267c1fb98733254139e47e9f87` mit den beiden neuen
Testdateien bestand der tatsächlich erneut ausgeführte Offline-Lauf **34/34**
Fälle: 13 neue Mehrpartnerfälle, 13 bestehende Fernabgleichsfälle und acht
Reihenfolgefälle; **0 Fehlschläge, 0 Fehler, 0 übersprungene Tests**.
Der neue Mehrpartnerblock dauerte laut JUnit 15,674 Sekunden, davon der reale
Timeout-/Rotationsfall 9,090 Sekunden. Der gesamte Gradle-Aufruf dauerte
1 Minute 1 Sekunde. Das sind Messwerte dieser Hostprobe, keine Gerätevorgaben.

Verwendet wurden JDK 21.0.13.1, Gradle 9.6.0, Compile-SDK 37.2 und
Robolectric 4.14.1 mit SDK 35. Die strikte Abhängigkeitsprüfung blieb aktiv.
[Der maschinenlesbare Nachweis](FERN-MEHRPARTNERTEST-ERGEBNIS.json) enthält
die einzelnen Fallnamen und Zeiten sowie die SHA-256-Werte der tatsächlich
geprüften neuen Quellen. Der Quellpatch liegt auf
`work/849-notes-mehrpartnertest` zur Übernahme über #849.
