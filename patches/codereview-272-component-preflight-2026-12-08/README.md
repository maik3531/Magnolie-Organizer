# #272 – Vorabprüfung des integrierten Erweiterungssatzes (08.12.2026)

**Status:** Geprüfter Teilpatch. Nicht der vollständige automatische Komponenten-/Runtime-Updatevertrag. Keine Produkt-main-Übernahme, kein Release. Eigene Teilreservierung nach Veröffentlichung der Fachübergabe beendet.

## Quellenbindung
- main `e002438e3594f0102c76f7ca9370ab6602b55584`, v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. Alle sechs zuvor untersuchten C#-Produkt-/Testblobs erneut identisch auf beiden Pins: ManagedAccountRuntimeUpdater.cs ee8c8d1829032cb4c3f150efa73d99e23d69611d, ManagedAccountRuntimePolicy.cs ca8285629549b3cd78be7251df6fe23c6bf28dbc, ManagedAccountRuntimeResolver.cs 615e9b2110f7f7bf0bd9719038f6a92e2479e058, ManagedInternetAccounts.cs ff95f4af7c1cb2ad1074fb3fb6689d3a518d5078, tests/ManagedAccountRuntimePolicyTests.cs f36a2f9231961001842a4df9eb3f965cf251e4e3, tests/ManagedInternetAccountsTests.cs 706e5cfe4af7de94a946b248a6620ebe674a3eaf.
- [Einzelpatch](https://github.com/maik3531/Magnolie-Organizer/blob/f9db9b1703234d30d58a5c7c0d866c544916b8f3/patches/codereview-272-component-preflight-2026-12-08/272-component-set-preflight.patch), Git-Blob `0abe70195eaa6d817a00ae6270900ecb29d23485`. Drei Dateien: eine Produktdatei, neue Regression, Einbindung in bestehende Testgruppe. Reviewzweig speichert Patch und CI, nicht neue ausgelieferte Produktdateien.
- #210/#256 sind separate erledigte Start-/Cache-/Downgradefixes; #275/#273/#242 bleiben getrennt. #272 vor und nach Prüfung gelesen; #64 EAS sowie Medienreservierungen unangetastet.

## Reproduktion auf tatsächlichem C#-Produktpfad
[Baseline-CI 48051527004](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48051527004), Head `3175f052663683afad26a48bbaee04b753b79ad0`, Job 147426172471, Windows Server 2022/.NET SDK 8.0.408. Das unveränderte vollständige CoreTests-Projekt kompiliert ManagedInternetAccounts.cs und ruft das tatsächliche PrepareProfile auf. Synthetisches altes Set 1.0, neue XPIs 2.0, echtes ZIP/Manifest, temporäre Profile. Kein Thunderbird-Prozess oder echtes Konto. Originalblob im Job gebunden. [Probe](ProfileSetProbe.cs), [Logauszug](baseline-ci-excerpt.log).
- Gültige TbSync-XPI, falsche EAS-Manifest-ID: Ablehnung, aber TbSync-Bytes und -Zeitstempel schon geändert (1/3).
- Gültige TbSync-/EAS-XPIs, falsche Bridge-ID: Ablehnung, aber beide Provider schon geändert (2/3).
- Vollständig gültiges Set: 3/3 geändert, Wiederholung ohne Änderung der XPI-Zeitstempel. Marker und user.js Hash sowie synthetische Kontodatei in allen Fällen erhalten. Kein realer Nutzerdatenverlust behauptet.
- Baseline 3/3 erwartete Beobachtungen, fachliches Soll 1/3 bestanden, zwei Negativfälle reproduziert.

## Korrektur und erneute Ausführung
Alle drei Manifestidentitäten und Versionsfelder mit derselben bestehenden Validierung prüfen, bevor das Profilverzeichnis, Eigentumsmarker oder XPIs beschrieben werden. Dieselbe Quellenliste für anschließendes Staging verwenden. StageExtension validiert beim eigentlichen Kopieren weiterhin; bisherige Cache-Stempel-/Digest-/Linkregeln unverändert. Kein ungefragtes Update, keine Rechteerweiterung.
[Candidate-CI 48052202574](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48052202574) @ `f9db9b1703234d30d58a5c7c0d866c544916b8f3`, Job 147428500734, Windows Server 2022/.NET SDK 8.0.408. Echter git apply --check, git apply, git apply --reverse --check bestanden. Kandidatenblobs im Job verglichen:
- ManagedInternetAccounts.cs abf9b0166c2a67bdcadee7be9918eb1628c04644
- ManagedInternetAccountsTests.cs 58c18d6765855e3132b31188dce7c443a2ee4a97
- ManagedAccountComponentSetTests.cs e170973d7aea9305dc8f764a4a77b2ec429e1828

Identische Probe am korrigierten Stand **3/3**: EAS-/Bridge-Ablehnung ohne Änderung aller drei alten XPI-Bytes oder -Stempel; gültiges Set komplett übernommen und Wiederholung ohne unnötige Stempeländerung. Zusätzlich dieselben drei neuen Fälle als permanente CoreTests-Regression und die bestehende ManagedInternetAccountsTests.RunAsync-Gruppe einschließlich RuntimePolicy, Profilisolation, Cache-/Stempel-/Kontovertragsprüfungen erfolgreich (keine getrennte Fallzahl aus dem Gruppenmarker ableiten). [Kandidatenlog](candidate-ci-excerpt.log). [Repositoryguard 48052202577](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48052202577) 2/2 Jobs grün.

## Grenzen und nächste Arbeit
Absichtlich enger Vorab-Guard statt ungeprüfter Transaktions-/Recovery-Architektur. Er sichert vor dem konkret reproduzierten ungültigen Quellmanifest; er ist keine atomare Drei-Datei-Transaktion bei Schreibfehler, Absturz, Quellenänderung nach Vorprüfung oder späterem Zielpfadfehler. Vorab und am Schreibzeitpunkt je einmal Manifestvalidierung; keine Laufzeitmessung, keine Behauptung einer Beschleunigung. Windows-Host-C#-/Dateisystemtest mit synthetischen XPIs, keine installierte Direct-/Store- oder echte Provider-/OAuth-/Profilmigration-/Readiness-Abnahme, kein Download echter Runtime. Release-Dateiblobs identisch, aber kein separater Release-Checkout ausgeführt. Lokaler Git-DNS/.NET blockiert; GitHub-Runner erfolgreich. Keine gleichartige verwaltete XPI-Staging-Implementierung außerhalb der Windows-Pfade im gelesenen Tree identifiziert, keine Plattformparität aus diesem Test ableiten.

Nächster konkreter Schritt #272: I/O-Fehler nach erster Ersetzung reproduzieren (z. B. gesperrtes zweites Ziel, erwartete alte Hashes), Crash-/Rollback-/Restart-Grenzen, unveränderte Provider-Cache-Stempel, authentifizierten gemeinsamen Runtime-/Provider-Komponentensatz mit unveränderlicher Generationsbindung und tatsächlichem Readback. Keine rohe Upstream-XPI als Ersatz. #272 bleibt offen.
