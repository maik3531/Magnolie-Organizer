# #128 – JVM/Robolectric-Regression: tatsächlicher Lauf und gezielter Testnachtrag, 26.12.2026

## Frische Basis und Koordination

- Main 753a5c8f8a9dd888e149b637a818deb407a29173. Gegenüber 2ad36b6f5eebd093eef01840b9e5e5b9e225a9cb ein Commit, vier Desktop-/Web-Testdateien; keine Notes-Datei. Frühere #128/#691-Übernahmen bleiben als Vorfahren erhalten.
- 17 GitHub-Releaseobjekte und Assetlisten frisch abgerufen: Linux/Windows/Handbuch v2.0.34 (05.12.2026, 10:18:36 UTC) @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Mac/Tablet 1.0.1 Beta im selben Release. Notes 1.0.22, Asset v2.0.31 (05.12.2026, 03:45:16 UTC) @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. v2.0.35 als Commit-Ref 422; kein neuer GitHub-Release. Keine Aussage über separat aktualisierte Stores ohne Nachweis.
- AGENTS.md, ARBEITSSTAND.md und jüngste #113/#128-Kommentare gelesen. Eigene enge Testreservierung 8089146927 aktiv; #1351/#938 unberührt.
- REST-Bestand in zwei Seiten nach ursprünglicher Erstellung: 124 Fachissues, 1 PR; hinzugekommen [], entfallen []. Inventar [hier](issues-current-2026-12-26-0952.json). Einzelneubewertung bleibt offen.

## Tatsächlich ausgeführter Test

[CI 51925257678, Job 160541675200](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51925257678/job/160541675200) auf 0986b898b426248393c0b9d0a594125f5a93c145, Testblob 3fe4657937f036f44859294be7a0db68a68be04c, Produktbasis 2ad36b6.
Rohlog 94266 Zeichen (Connector), 09:04:52 UTC:

    ScopedDataRuntimeTest > channelLossStopsOrdinaryActorCompletionAndRetainsEvidenceAcrossSqlRetry FAILED
        java.lang.AssertionError at ScopedDataRuntimeTest.kt:1957
    1 test completed, 1 failed
    BUILD FAILED in 3m 46s

Checkout, Java 21/SDK, Kotlin- und Testkompilierung erfolgreich; genau ein Laufzeitfall. Zeile 1957 vergleicht erwartete und tatsächliche Outbox-Zeile nach erneutem retire. Gemäß vorangegangenen Assertionen im selben Pfad wurden Fenstergrenze, 65 Entscheidungsframes, Rollback mit identischen Outbox-/Run-/Meta-/Buchdaten, Zähler null und anschließend Zustand cancelled erreicht; die endgültige Zeilenerwartung war rot. Nachfolgende Due- und Wiederöffnungskontrollen nicht erreicht. XML-Verifikation skipped; keine Artefakte. Abweichende Zeile/Spalte im ersten Rohlog nicht enthalten. Kein bestätigter Produktdefekt.

## Enge Testrevision

TelefonDatenbank.kt Blob f8d93b72936ac68ee86e7710ed7ec5a627466a0d, stopActorRun Zeilen 2091ff: parkt alle Frames mit passendem Peer/Run, nicht nur die 65 neu ausgewählten Entscheidungselemente. Mögliche zusätzliche bereits vorhandene markierte Fixture-Nachrichten sind eine plausible Erklärung, nicht der bewiesene Grund. [Revision 6a5598ec](https://github.com/maik3531/Magnolie-Organizer/commit/6a5598ec2e851cd7a431861e84b4f8ed2d40ca5f) klassifiziert die vollständige vorherige Outbox anhand ihrer entschlüsselten Wire-Zugehörigkeit, verlangt alle 65 Entscheidungsframes, prüft fremde Zeilen bytegleich, liefert Spaltenindex-Diagnostik und JUnit-Auswertung auch bei Fehler. Testblob 161ae5078a0a5b5254f33f0f33fcaafd1348b7a1, Workflowblob a4dfce4d36efb2aaccc4e093c194fe34b6db3888. Zwei Dateien gegenüber Produktbasis (73/3 Test, 69/0 Workflow), keine Produktänderung. Beide Blobs rückgelesen; Ref mit erwarteter Elternrevision 0986b898 aktualisiert.

[Run 51931148593, Job 160560231675](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51931148593/job/160560231675): Checkout/Basis/JDK/SDK grün, Gradle in_progress beim Abruf. Kein neuer Erfolgsnachweis. [Fachnachtrag](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-8090219158) rückgelesen. Nächster konkreter Schritt: genau diesen Lauf inkl. JUnit-Ausgabe prüfen, ggf. belegten Test- oder Produktfehler getrennt behandeln; keine identische Wiederholung. Testreservierung bleibt bis Auswertung aktiv. Native Geräte-/Netz-/Paketabnahme bleibt offen. Kein Produkt-main-Merge, kein Release; Gesamtabschluss nicht erreicht.
