# #471 – Android-Schriftprovider: Aktualitätsabgleich 06.12.2026

Basis: [main ae9d8123](https://github.com/maik3531/Magnolie-Organizer/commit/ae9d8123967ad2643b274294e0db1874d884b53d), [Release Tablet 1.0.1 aus v2.0.34](https://github.com/maik3531/Magnolie-Organizer/commit/a70e3f2ee2cdaf3480757d9c871b3ac7f060820b). [Fachissue](https://github.com/maik3531/Magnolie-Organizer/issues/471#issuecomment-7450382799). Keine eigene Implementierungsreservierung; kein Produktpatch.

## Historische und aktuelle Evidenz
Issue-Body, alle bisherigen Kommentare, Timeline (48d66a74 nur Doku), Suchabfrage FontsProvider und verknüpfte #463 (geschlossen/konsolidiert #121), #795, #848 (geschlossener Druckfall), #907 (Druckteilfix), #810 (Paketrelease) und #922 (Codex-Druckdiagnostik) gelesen. Historischer API34 google_apis-Lauf 42561105295 auf c00b0ff8, erneuter nativer Befund auf 20b73834 (Kommentar 7229360641, WebView 113.0.5672.136, APK ac6e073caa51b6684f355ab697b6677db58e5fd07f64a59cd65a05b71e375cb4): System-Kill wegen FontsProvider nach GMS-ANR, nicht eigenständiger Organizer-ANR. SAF nicht erreicht. Kein Nachweis eines Datenverlusts. Keine aktuellen Paketbytes oder neuer Lauf geprüft. Keine passende abgeschlossene Dublette für diesen speziellen Mechanismus festgestellt.

## Blobvergleich, unter Magnolie-Organizer-Android-Tablet-Beta/
| Datei | v2.0.34 | main |
|---|---|---|
| app/build.gradle.kts | 0b74342330beed57777e21417d0d719cc407b0ea | 4b9f60888556e0f06197418ceb93385d89b64b3c |
| app/src/main/AndroidManifest.xml | 8bd681d1951178a429798ec0708abd3bfa3fbb66 | identisch |
| app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/MainActivity.kt | a5613f8843ec8bd6f897471722ec01b86a74cb41 | 318a6b489c416b6652a39ade325d9d3b2d0cd779 |
| tools/project-web.cjs | 1ed91725cd1f197b5f386951cb95a407bc7558e4 | 0bc7584d0ea82b3afd31070d3333715d790aefb1 |
| tools/native-checks.py | f8627779d061b2867b8b07ef3a780ede2c292621 | 09ed403f149f4ba3ae68aba088a755b3f00dcd6a |
| app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/UnsupportedWebViewScreen.kt | d00665b227c46c87cc09682b85803fe7522ae58c | identisch |
| app/src/androidTest/java/io/gitlab/maik3531/magnolietabletbeta/NativeTabletInstrumentation.kt | d00a927831a7324de18883ad02561b315b369913 | 84f5011a34fa50a1fc5f54307cd3330c1795eafe |

Main-Quellpfade: project-web.cjs 102–114 kopiert und prüft Windows-Fontdateien. MainActivity 191–274 erzeugt Android-WebView, blockiert Fremdursprünge, verwendet AssetLoader und protokolliert monotone Startphasen. Manifest verwendet System-Theme Material.Light.NoActionBar; keine ausdrückliche Google-Fontprovider-Deklaration im Hauptmanifest. Keine vollständige transitive oder APK-Manifestprüfung. Der Renderer-Verlusthandler 230–234 kann einen vom ActivityManager beendeten Host nicht wiederherstellen. Der Systemdienstbezug kann unabhängig von Web-CSS entstehen. native-checks.py 42–126 und 278–309 enthält bereits Auswertung von ActivityManager, WebView, Exit-Diagnostik und GMS-Prozesszustand; Diagnose bei Fehlerende erfasst nicht zwingend den Entstehungszeitpunkt der Bindung. Ein pauschaler Font-/GMS-Workaround wäre unbelegt.

## Prüfgrenze und nächster Schritt
Lokaler Check auf adb, emulator, Android SDK und /dev/kvm ohne Treffer. Kein Androidlauf, keine neue Regression ausgeführt, keine persönliche Datei, kein neuer Patch. Zwei zusätzliche Dateiabrufe (Release-Manifest bzw. release-native.py auf Tag) meldeten 404; keine Aussage über deren historische Inhalte. Mit regulär autorisiertem frischem API34-Gast und aktuellem App/Test-Paar den Zeitpunkt der Providerbindung vor/nach WebView-Konstruktion, sichtbarer Seite und SAF über redigierten Providerstatus, PID und vorhandene Startphasen erfassen. Unveränderte Ressourcen und Grenzen, kein Abschalten von Google-Diensten, API35/AOSP getrennt. Nur belegte Produktursache korrigieren. SAF weiterhin separat offen. #922 nicht doppeln.

## Bestandsänderung
#924 hinzugekommen, P1, Windows-Verdacht aus #914. Thread ohne Kommentare zum Abrufzeitpunkt; noch keine fachliche Quellprüfung. 93 offene Issues, zweite Seite leer, 0 offene PRs bei Laufbeginn. Release-/Tag-/Assetdaten frisch gelesen: Desktop 2.0.34, Mac/Tablet 1.0.1 aus v2.0.34 a70e3f2e; Notes direkt 1.0.22 aus v2.0.31 3d3a9682. Store laut #113 2.0.34.0; F-Droid/Play Store in diesem Lauf nicht separat live verifiziert. Keine eigenen Schließungen oder Releases.
