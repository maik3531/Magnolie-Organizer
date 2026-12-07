# #849 – Rechnerwechsel und gebundene Sitzung, 07.12.2026

P2, weiterhin relevant: native Mehrpartner-/Bluetooth-/Fernwegabnahme. Kein neuer Produktfehler im geprüften Guardumfang, kein Produktpatch. #148 und der übernommene Testhandoff nicht erneut anwenden. Keine eigene Implementierungsreservierung begonnen; nur lesende Neubewertung und isolierte Hostprobe.

## Quellenbindung
- main e002438e3594f0102c76f7ca9370ab6602b55584; Notes 1.0.22 Direktrelease v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a; Notes-Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c.
- Historische geprüfte Basis f3159761264638267c1fb98733254139e47e9f87; Testhandoff f1c8518b75d8ebba65b83043762c07377c648181; Übernahme 25c7ada22f23d864ab6b7b733f930921854c15e4 laut [Codex-Kommentar](https://github.com/maik3531/Magnolie-Organizer/issues/849#issuecomment-7256257983).
- Vollständige Git-Trees, Filter Blobs unter magnolie-notes/ und shared/: main 1000, historische Basis 996, Handoff 1000, beide Releasepins je 1001; gegenüber Handoff nur drei andere Notes-Testblobs geändert/ergänzt (GalleryIncomingRowsTest.kt, PersonalSyncActorTransportTest.kt, PhoneWebcamWerkDispatchTest.kt). 648 Blobs außerhalb /src/test/ und /werkzeuge/ je main/Handoff/Basis bytegleich, einschließlich Buildkonfiguration und shared. Kein neuer Lauf der historischen 34/34 Release-JVM-Fälle; Quellenbindung weiterhin gegeben für main.
- Vier Handoff-Dateien auf main und beiden Releasepins vorhanden und blobidentisch: FernMehrpartnerHost.kt 517c74e943138d08a43bee418af42e457cd1b0bc, FernMehrpartnerTest.kt c41c0237517708408f3b232d7e130e74eddbc1bf, FERN-MEHRPARTNERTEST-ERGEBNIS.json 11c33d0555357815ce1d412e465419ac087d3b6f, FERN-MEHRPARTNERTEST.md cf888745bfa4a49bfa30def39900b349b0222daa. Ergebnis-JSON rückgelesen: 34 Tests, 0 Fehler/Fehlschläge/Skips, 29.11.2026.
- Die beiden Releasepins unterscheiden sich von main im Filter um je 10 Blobs, darunter sechs Build-/Produktdateien (Ablage, PersonalNoteMode, PersonalSyncProtokoll, TelefonDatenbank, TelefonWerk, app/build.gradle.kts). Historische 34/34 nicht pauschal als Release-Neulauf behaupten.
- TelefonWerk.kt main 4be4da210ac7492dbc1b464c113918c75b1e8bbf; Notes-Quelltag 127ac82cf99bf5d325cf04093e2c4f8965ee4fb3. Sechs vollständige Methoden über main, historische Basis, Notes-Quelltag und Direktrelease textidentisch: knownReconnectTarget, selectComputer, disconnectComputer, closeTransport, sessionTransportAktuell, peerEffect. selectComputer erhöht Paarungs-/Lifecycle-/Identifiergeneration, schließt Transport vor storage.selectPeer, speichert alte Peer-Einstellungen; Trennen vergleicht ID und Schlüssel. Diese Reihenfolge statisch gelesen, nicht im Android-Lifecycle ausgeführt.

## Neuer tatsächlich ausgeführter isolierter Kotlin-Hostlauf
Drei unveränderte entnommene Methoden knownReconnectTarget, sessionTransportAktuell, peerEffect. Synthetische Peers, Pipe-/Storage-/Empfangs-Doubles, manuell gesetzte Sitzungszustände; keine echte Crypto-/Queue-/Android-/RFCOMM-Integration. Die Probe prüft insbesondere A→B→A, alte Generation trotz gleicher ID/Schlüssel, altes Channelobjekt bei neuer Generation. Kotlin 1.9.0, JDK 21.0.12.1. Ausgeführt:
```sh
kotlinc 849-guard-probe.kt -include-runtime -d probe.jar
java -jar probe.jar
```
SHA-256 der tatsächlich ausgeführten Quelldatei: cca9f1dcba269d46686070986c20bf317f0e8a7c2e33d57c51f2e663abf8373e; Git-Blob 5fa828c6b7f34439cce059cc8f4077acf5aad66f. Warnung: ungenutzte lokale Variable da. Ergebnis 13/13:
```
PASS three saved identities: explicit B offline, C and unknown online, do not switch
PASS automatic fallback excludes unverified C and unknown X
PASS A initially accepted
PASS A old channel and peer rejected after switch to B
PASS B current channel and peer accepted
PASS A-B-A old generation still rejected even with same key and ID
PASS A-B-A old channel rejected even when current generation supplied
PASS current A channel but wrong key peer rejected
PASS receive scope revoked rejects side effect even with matching generation
PASS disabled transport blocks same current channel
PASS retired pipe blocks same current channel
PASS pre-establishment only explicit non-established path allowed
PASS new A current accepted after restoration
TOTAL 13/13
```
Die Transportarten sind nur synthetische Zustandslabels. Kein Beweis, dass reale selectComputer-/Bluetooth-/Reconnect-Threads diese Zustände immer korrekt herstellen; kein Beweis tatsächlicher getrennten Queue/SaveACK-Abarbeitung. Git-DNS blockiert (Could not resolve host: github.com), kein Gradle vorhanden. Keine physische Geräteabnahme.

## Rest
Zwei gespeicherte Identitäten auf echten autorisierten Testgeräten wechseln A→B→A, getrennte Warteschlangen, Freigaben, alte verzögerte ACK/Frames und authentisierte neue Kanäle beobachten; mit echter RFCOMM-Strecke sowie getrennten Netzen/WAN und dauerhaftem Organizer-SaveACK prüfen. #128 transportübergreifende Automatik und #938 Internetfreigabe getrennt; #938 Codex aktiv. #849 bleibt offen, keine neue Freigabe.
