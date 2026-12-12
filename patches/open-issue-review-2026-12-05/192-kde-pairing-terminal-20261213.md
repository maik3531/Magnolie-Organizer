
## 13.12.2026 – #192 KDE-Pairing-Terminalstatus: neuer isolierter Teilpatch

- Main `adfa7dfe100453e9a63b747bf0b3e206edddf60e` (+2 Commits, nur ARBEITSSTAND.md / #1157). 17 GitHub-Releases und drei Tag-Commits frisch gelesen: v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (Linux, Windows, KDE, Handbuch; Mac/Tablet 1.0.1 Beta als Assets); Notes direkt 1.0.22 in v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c; F-Droid 1.0.21 live; Store bereits veröffentlicht, 2.0.34.0 laut Projektbericht, exakte Paketbindung offen.
- #192 [Einzelpatch](https://github.com/maik3531/Magnolie-Organizer/commit/6c859ed759f8d37e0180981911cb7df428fccce5.patch) auf obiger Basis. Zwei überlappende Pending-Reads können eine bereits beobachtete terminale Phase/State überschreiben. Kontrollierte V8-Methodenprobe mit vollständiger Produkt-Pairing-/Statusprojektion und synthetischem Job/Transport: je 1/6→6/6, zusammen 2/12→12/12. Drei Blobs rückgelesen, zwei Produktdateien eindeutig rückwärts rekonstruiert, Testsyntax geprüft. [Fachübergabe](https://github.com/maik3531/Magnolie-Organizer/issues/192#issuecomment-7662389355), Teilreservierung 7662361518 bis integrierter Auswertung aktiv. [Windows-Archivgate 49042884007](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49042884007) in_progress/offen, Guard 49042883991. Keine erneute Auslösung. Reguläre RPC-/DOM-Tests nicht als bestanden behaupten; keine echte Kopplung, keine installierte Abnahme. Call-Patch 50c5a212 nicht Teil dieser Lieferung.
- 118 offene Fachissues / 12 PRs; {"P1":65,"P2":43,"P3":10}; hinzu #1158, entfernt #1147 (Codex-Abschluss), #1143/#1144/#920 neue Fachberichte, keine Konkurrenz. Vollständiger Metadatenabgleich, keine vollständige erneute Einzelprüfung.
- Abschlussbedingung nicht erfüllt. Nächster Schritt: tatsächliche integrierte #192-KDE-Prüfung in beiden Webroots und Guard auswerten; #161 getrennt. Weitere unabhängige P1-Patchlücken, #471 nur freigegebener alleiniger Slot. Kein eigener main-Merge, Release, Issue-Schließung oder neue Automation.

[Prüfbericht](open-issue-review-2026-12-05/192-kde-pairing-terminal-20261213.md) · [Inventar](open-issue-review-2026-12-05/issues.json).

### Quellen und Reproduktion

Auf aktuellem main und Release wurden die vollständigen Pairing-Toolfunktionen auf Linux und Windows verglichen (vier Abschnitte je 10.239 Zeichen, exakt gleich). Eingabeblobs Linux main e78fe45cd22314393f4cca5d11ef1d93cca181b4, Release f61b99afa2011f57b0d504378ef008bb3cbe2bd3; Windows main 36ee980611ee390eab78729a1411d4aacc86bb32, Release 234660842c215f55f3374da28e3821bf12de8b7f; regulärer Test d36225b27d390084975035b333a76ddef372df59. Der ursprüngliche reproduzierende V8-Lauf auf allen vier Pins verwendete die vollständige Pairing-Toolfunktion und eine Projektionsidentität, 3/3 Rennen je Pin. Der erste Harnessversuch scheiterte an fehlendem AbortController; ein reiner Controller-Stub ersetzte ihn. Danach Rot/Grün auf main mit **zusätzlich tatsächlicher vollständiger mcpKdeVerbindungStatus-Projektion**, synthetischen nativen Antworten und vorgebundenem Pending-Job. Kein RPC-/DOM-/Bridge-Transport im Hostharness.

| Fall | Linux alt/neu | Windows alt/neu |
|---|---|---|
| paired, dann altes failed | rot/grün | rot/grün |
| paired, dann alte pending-Liste | rot/grün | rot/grün |
| failed, dann späteres paired | rot/grün | rot/grün |
| falscher Fingerprint, dann paired | rot/grün | rot/grün |
| paired, dann ungültiger Snapshot | rot/grün | rot/grün |
| pending, dann paired (Kontrolle) | grün/grün | grün/grün |

Reproduktion: zwei Status-Calls am selben session-owned Pending-Job auslösen, beide nativen Read-Promises zurückhalten, zweiten mit Terminalzustand (bzw. positive Kontrolle pending) auflösen, Ergebnis speichern, ersten mit anderem Snapshot auflösen. Bei terminaler Beobachtung das gesamte Resultat auf Gleichheit prüfen; bei pending die erlaubte Transition prüfen. Aktuelle Truststore-Identität weiterhin separat via connection_read; keine tatsächliche Pairing-Entscheidung oder Berechtigungsänderung. Die zuerst beobachtete terminale Phase ist historische Jobbeobachtung, keine Garantie aktueller Erreichbarkeit. Late Promise-Rejections und pending→pending Reihenfolge nicht geändert. Die sechs regulären RPC-/DOM-Fälle befinden sich im vorhandenen Test mcp-kde-pairing-jobs.js, Syntax mit V8 Function geprüft; tatsächlicher regulärer Lauf noch nicht ausgewertet.

Kandidatenblobs aus GitHub rückgelesen: 9b62d2188a8e33249020cf194f3bb4a066df3296 (Linux), 17f60c4c17b9a630129e52553596934065de3790 (Windows), d48585fa6af2202f0f001268eb7b150857ebbf66 (Test). Isolierter Branch review/192-kde-pairing-terminal-20261213. Kein lokaler Git-Apply, keine native Geräte- oder Installationsprüfung. Kein neues Release, kein eigener main-Merge.

### Weitere Fachberichte

#1147 [Codex-Abschluss](https://github.com/maik3531/Magnolie-Organizer/issues/1147#issuecomment-7661768817): API34-QR sichtbar, Antippen und Dekodierung erfolgreich laut Fachbericht; #1157 auf main, privates Bild nicht unabhängig gelesen. #1158 neuer offener Codex-Umfang, #1143/#1144 und #920 neue Berichte gemäß Inventar. Keine konkurrierenden Änderungen. Aktueller main beim Abschlussabruf: `adfa7dfe100453e9a63b747bf0b3e206edddf60e`; falls abweichend, vor weiterem Patch neu vergleichen.
