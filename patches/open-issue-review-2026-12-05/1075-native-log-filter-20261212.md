# #1075 – native Diagnoseauswertung und fehlender logcat-Filter (12.12.2026)

Basis main `bae3930cf20e34ebae8bf2ca2a5bc7f8b18c963c`. Originaljob [48988264422/150676659170](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48988264422/job/150676659170) auf `d86c5d6773e674921a7e1ac4702d64f4886a41cf`, completed/success, API34/google_apis/x86_64, WebView 113.0.5672.136. SourceHash `c5c7fc086b7397f22c979b47589701cbfbd31ac4b7888fbb35681aa34f95f97b`. [Originalartefakt](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48988264422/artifacts/16622569434), 15.768.227 Bytes, SHA256 `0b0539fb51669cb8b39cacc7de7649cc6ae5baca943785d5934a341932ed6446` tatsächlich entpackt und ausgewertet.

52 JUnit-XML-Suites: 454 Tests, 0 Fehler, 0 Skips, darunter 5/5 BridgeFailureDiagnosticsTest; beide APK-Bauten grün. Vier native Dateistufen, 13/13 Fachchecks, letzter Test bei 439,9 s. Aus den drei Originalbeobachtungen (SHA256):
- Phase 1 `95834d6a4c267623f4134edd303611839325cbb3bc21435c793568288531386c`
- Phase 2 `b494d88e35b6e4aef205a221301816284225fa1956a142160d60d389263c031d`
- Phase 3 `638d0feb76e94b07d6c295a4307d792a5963ea46b2638489c68e3a62bf56f2d8`

Alle drei before-open-picker: Status Failed, ready=true, documentBusy=false, activeRequest=null, erwartete Quelle fehlt. Bei saved: Status weiterhin Failed, documentBusy=false, erwartete Quelle vorhanden. Der Fehler ist reproduziert, keine ICS-Datenverlustbehauptung. Original android-test-log.txt 877 Zeilen, 112 MagnolieStartup, 0 MagnolieBridge; keine Entwarnung: exakte Quelle tools/native-checks.py Zeile 281 verwendet logcat -s mit Tag-Whitelist, die neue Warnung fehlt. Deshalb war die frühere Diagnoseerfassung fehlerhaft. Keine kausale Zuordnung zu Chromium-Cachemeldungen.

[Reviewcommit 905a7a30](https://github.com/maik3531/Magnolie-Organizer/commit/905a7a30cf03827a38c83eafbb280e579cebfc12) korrigiert ausschließlich die Tag-Whitelist (MagnolieBridge:W) und Push-Trigger. Zwei exakte Diff-Hunks und Zweigkopf rückgelesen; keine Produktänderung, keine zusätzlichen Nutzdaten oder Ressourcen. [Folgejob](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48994420042/job/150696145341) in_progress beim Abruf; keine neuen Tests als bestanden behauptet. [Fachkommentar](https://github.com/maik3531/Magnolie-Organizer/issues/1075#issuecomment-7655036103) hinterlegt. Eigene Teilreservierung aktiv bis Originalauswertung.

## Bestand
126 offene Fachissues, 11 PRs, {"P1":75,"P2":41,"P3":10}, hinzu #1119, geschlossen durch andere #1103, #1104, #1105. #973 neue Fachberichte, keine eigene neue Windows-Testausführung oder öffentliche Integration belegt. F-Droid-Abruf aktuell nicht erreichbar, letzter dokumentierter Stand 1.0.21; Release/Tags/main unverändert. Kein Gesamtabschluss, keine Pause, kein Produkt-main-Merge oder Release.
