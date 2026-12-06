# Windows #924: persönliche Freigaben ohne Medienabbruch

## Ergebnis des Hostvergleichs

Ausgangsbasis: `9655e347355384fc30429ccccb41bded9f43ddbd`.
Die betroffene ursprüngliche Produktdatei ist bytegleich mit `v2.0.34`
(Git-Blob `86cd2126ffe9f1980669848efd332200f6440fbb`).
Der separate Testcommit `d4891725053af52f92d780d8523f3f848f27ad6e` enthält die
Regressionstests ohne Produktkorrektur. Auf Linux reproduziert der ausgeführte
Windows-C#-Code den Fehler in allen sechs persönlichen Umschaltungen.

| Prüfung | Ohne Korrektur | Mit Korrektur auf dem Host |
| --- | --- | --- |
| Drei persönliche Grants jeweils ein/aus | 6 Fehler | 6 bestanden |
| Acht neue Kontrollgruppen | 8 bestanden | 8 bestanden |
| Bestehende ACK-/Dateirechte-/Transport-/Metadatenkommandogruppen | separat bestehende Tests | 13 bestanden |
| Release-Kompilation | erfolgreich | 0 Warnungen, 0 Fehler |

Der Nachweis verwendet einen echten verschlüsselten TCP-Loopback-Leser,
beidseitige Hello-ACKs, dauerhafte Grant-Speicherung, Beobachtung vor dem neuen
ACK und eine anschließende Heartbeat-Barriere. Der Test setzt keine
Medien-Erfolgszustände. Details und Befehle stehen im
[Prüfablauf](../../magnolie-organizer-windows/tests/MEDIA-GRANT-ISOLATION.md).
Die [maschinenlesbaren Belege](host-results.json) enthalten Quell- und
Protokollprüfsummen. Der veröffentlichte Rotnachweis stammt aus dem exakten
Testcommit auf dem Ubuntu-CI-Runner; Zeitstempel und Farbsteuerzeichen wurden
aus dem Testauszug entfernt. Absolute Scratch-Pfade in den lokalen
Korrekturprotokollen wurden durch `repository/` ersetzt.

## Begrenzung der Korrektur

Nur `DeviceFileConnectionMetadata.cs` ändert Produktverhalten. Der bisherige
vollständige Metadatenvergleich bleibt erhalten. Ein zusätzlicher Vergleich
gilt ausschließlich beim vorhandenen, bereits ausgehandelten Original-Leser:
Beide Grant-Bodies müssen das vollständige Schema erfüllen; die neue Revision
muss höher sein. Nur `personal_notes_sync`, `personal_tasks_sync` und
`personal_deletions_sync` dürfen unterschiedliche Boolean-Werte besitzen.

Die vollständigen gespeicherten Grants und die passende sichere ACK-Receipt
werden weiterhin unverändert geprüft. Ein während der Prüfung abgeschlossener
Metadatenwechsel wird nur anhand des zuvor ausdrücklich erhaltenen
Receipt-Objekts und des vollständigen neuen Nachrichtenkörpers anerkannt.
Dadurch wird der gewöhnliche Metadatenpfad nicht pauschal gelockert. Die neuen
Vergleiche führen innerhalb des vorhandenen Locks keine Speicherzugriffe aus.

Geänderte andere Grants/Capabilities, ungültige Schemas, fehlgeschlagene ACKs,
Replay, Pairing, Schlüsselwechsel und Restore behalten ihre Sperrwirkung.
Datei-SEND-/RECEIVE-Rechte und die Direct-END-/Saved-Recovery-Pfade sind
unverändert; ihre vorhandenen Schutztests werden zusätzlich ausgeführt.

## Windows- und CI-Nachweis

Der [gezielte CI-Lauf des Ausgangscodes](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47629323678)
hat den Testcommit auf Ubuntu 24.04 und Windows Server 2022 ausgeführt.
Ubuntu: sechs beabsichtigte Regressionsfehler, alle acht neuen und 13 bestehenden
Kontrollgruppen bestanden. Windows: dieselben sechs Fehler sowie sechs Fehler
bei der tatsächlich gespeicherten und bestätigten Medienwahl; alle zehn neuen
Kontrollgruppen, 13 bestehenden Schutzgruppen und beide Saved-Recovery-Gruppen
bestanden. Jeder persönliche Fehler trat erst nach erfolgreichem Setup und
dauerhafter Grant-Speicherung, vor dem neuen sicheren ACK auf.

Der DPAPI-Pfad blieb unverändert. Echtes Medien-OFF und ACK-Ausfall mit vorher
bestätigter Auswahl bestanden. Die Foto-Wiederaufnahme benötigte 42,90 Sekunden,
die Video-Wiederaufnahme 13,13 Sekunden. Die
[CI-Zusammenfassung](baseline-ci-results.json) verweist auf die vollständigen
Testauszüge.

## Abgeschlossener Korrekturlauf

Der [Korrekturlauf 47629649951](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47629649951)
auf dem exakten Quellcommit `49874443f48313da49cfda4fd22a2a3ac9118df3` ist
erfolgreich abgeschlossen. Die Tests sind gegenüber dem getrennten
Rotnachweis unverändert.

| Umfang | Ubuntu 24.04 | Windows Server 2022 |
| --- | ---: | ---: |
| Neue Original-Leser-/Grant-Prüfgruppen | 14/14 | 22/22 |
| Bestehende ACK-/Dateirechte-/Transport-/Metadatenkommandogruppen | 13/13 | 13/13 |
| Native Foto-/Video-Saved-Recovery | unter Linux nicht registriert | 2/2 |
| Gesamt | **27/27** | **37/37** |

Beide Builds: null Warnungen, null Fehler. Unter Windows blieben die
gespeicherte und bestätigte Medienauswahl sowie der bereits eingefangene
Original-Leser-Nachweis bei allen sechs persönlichen Änderungen erhalten.
Medien-OFF entzog den Import-Nachweis; der tatsächliche ACK-Schreibausfall
beendete den Reader. Foto-Saved-Recovery bestand in 42,21 Sekunden,
Video-Saved-Recovery in 13,52 Sekunden.

[Maschinenlesbarer CI-Beleg](candidate-ci-results.json)
· [Windows-Testausgabe](candidate-ci-windows.log)
· [Ubuntu-Testausgabe](candidate-ci-ubuntu.log).
Die Auszüge entfernen ausschließlich CI-Zeitstempel und Farbsteuerzeichen.

Das [eigenständige Patchfile](../../patches/issue-924/windows-media-grants-924.patch)
wurde aus genau diesem Kandidaten erzeugt. Einspielprüfung und tatsächliches
Anwenden erzeugen bytegenau alle sechs geprüften Dateien; die
[Patch-Prüfsumme](../../patches/issue-924/patch-application.json) ist dokumentiert.
Spätere Beleg-/Dokumentationscommits ändern diesen geprüften Produkt- und
Teststand nicht. Eine unabhängige Quellprüfung fand im Vergleich, in der
Receipt-Bindung und in den neuen Tests keine blockierenden Restbefunde.

Eine Abnahme des exakt bezeichneten installierten Windows-/Notes-Paares ist
separat erforderlich. Dieser Prüfpatch veröffentlicht keine Pakete und schließt
[Issue #924](https://github.com/maik3531/Magnolie-Organizer/issues/924) nicht.
