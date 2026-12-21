# #194 Wetter-Handbuch – 21.12.2026

Basis main `b46c9c3238e030b5c5a628ca3eb0c72bf4177b96`; v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, veröffentlicht 05.12.2026 (Linux/Windows/Handbuch); Notes 1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c, Mac/Tablet 1.0.1 Beta. Review-Elterncommit 8b6c8ab8629ba63adcf2871cb725b2de1fffc323; #113/#194, AGENTS/ARBEITSSTAND und älteste 25 offene Treffer gelesen. #128/#691 offen, #912 geschlossen (Status, keine neue Funktionsprüfung); fachliche Gesamtinventarprüfung offen. #194-Zuständigkeit 7904270744 vor Veröffentlichung frisch rückgelesen. Wetter-/Handbuch-Issues und PRs einschließlich #1191 (separater Paketkatalogtest) abgeglichen.

[15. abhängiger Patch](194-weather-handbook-20261221.patch) (Git-Blob 5b7a47fb0ca489865591d91b43a58b3df04ac3c1). 24 Dateien: Handbuchquelle, Extraktionsmarker, POT, 19 PO und zwei Regressionstests. Nach den 14 zuvor übergebenen Patches anwenden, da die MCP-Beschreibung das neue Werkzeug voraussetzt. Keine Produktlogik oder Freigabeänderung.

**Bestätigter Widerspruch der veröffentlichten Dokumentation:** v2.0.34-Handbuchquelle enthält die wttr.in-Exklusivaussage und dieselbe falsche Windows-Antwortgrenze. Windows WeatherRequests.cs ist in v2.0.34 und main blobidentisch (59f1062e03e9d3b58f3487dde94aebd9e8a15056), HTTPS/HTTP und Open-Meteo-Fallback, 1 MiB pro Antwort. Beide OwnProfileFallback-Quellen blobidentisch zwischen Release und main. Linux-Release- und main-Quellen enthalten die relevanten Fallbacks und Antwortgrenzen. Main: magnolie-organizer/bin/magnolie-organizer (wetter_abrufen, _wetter_text_holen, _wetter_open_meteo, _persoenliche_benutzerdaten), magnolie_own_profile.py resolve; Windows WeatherRequests.cs FetchAsync, WeatherLocation.cs Select, BridgeDispatcher.cs FetchWeatherAsync, OwnProfileFallback.cs Resolve; beide Webroots wetterOrtAusAbsender, wetterIntervallMillis, planeWetterAktualisierung, fordereWetterAn. Nur de/en wird als Wettersprachparameter gesendet, Linux über _feiertag_sprache, Windows über CurrentUICulture. Eigenprofil nur als lokaler Fallback bei fehlender LibreOffice-Ortsangabe. GUI-Cache und MCP getrennt. Das neue MCP-Werkzeug gehört nur zur Reviewserie, nicht als bereits veröffentlicht behaupten.

Auch der bisherige Handbuchtest schrieb die falsche Aussage „no analogous response-size limit“ fest; ersetzt durch positive Provider-/Grenz-/MCP-Kriterien und negative Alttextprüfungen. Neuer gezielter Test prüft die tatsächliche Übersetzung über alle 19 kompilierten MO-Kataloge, HTML-Struktur und Begriffe. Englisch aus tatsächlicher Handbuchquelle.

Tatsächlich in diesem Lauf: 24 eindeutige Quellabschnitte vollständig vorwärts/rückwärts rekonstruiert; 20 PO/POT-Einträge aus Originalkatalogen abgeglichen und nach Serialisierung wieder gelesen; 19 Übersetzungen mit 8 Kernbegriffen und ohne englische Ersatzfassung, identischer englischer Marker und Seiteninhalt. Das sind JS-String-/Quellprüfungen, keine Git-CLI-/msgfmt-/JSDOM-/Geräteprüfung. Erste Sammelaktion stieß an die Toolaufrufgrenze, danach in zwei geprüften Gruppen erzeugt. Lokaler Remote-Git-Lookup scheitert an DNS, msgfmt lokal nicht installiert. Sprachliche Muttersprachlerabnahme nicht durchgeführt.

Nach git apply den vorhandenen Generator ausführen:
```sh
python3 magnolie-handbuch/werkzeuge/pot_erzeugen.py --update-markers
python3 magnolie-handbuch/werkzeuge/kataloge_bauen.py
for lang in $(cat magnolie-handbuch/po/LINGUAS); do
  python3 magnolie-handbuch/werkzeuge/katalog_pruefen.py magnolie-handbuch/po/magnolie-handbuch.pot "magnolie-handbuch/po/$lang.po" || exit 1
done
python3 -m pytest -q magnolie-handbuch/pruefungen/katalog_test.py -k 'effective_sources or all_catalogs_cover or weather_privacy'
```
Marker/POT kanonisch aus dem Quellbestand generieren (sortierte Extraktion), generierte JS/MO nicht manuell bearbeiten. Gezielte reale CI-Auswertung noch offen; eigene Teilreservierung bleibt bis dahin aktiv. Keine Liveprovider-, GUI-/IPC-/Paketabnahme, kein main-Merge, Release, Abschluss/Pause.


**CI-Nachtrag 21.12.2026:** Isolierter Prüfzweig `review/194-weather-handbook-ci-20261221`, Commit `20ac50aa24427bdfa4dcd614e9e2d926a46873ee` direkt auf main, unveränderter Patchblob `5b7a47fb0ca489865591d91b43a58b3df04ac3c1`. [Katalog-/Handbuch-CI](https://github.com/maik3531/Magnolie-Organizer/actions/runs/50748942504) und [Storage-Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/50748942356) eingereiht, noch kein Ergebnis. Nur Prüfzweig, keine Übernahme oder Veröffentlichung. Nächster Schritt: tatsächliche Jobprotokolle, ggf. Korrektur und erneute Prüfung, danach Übergabe und Ende der eigenen Teilreservierung.
