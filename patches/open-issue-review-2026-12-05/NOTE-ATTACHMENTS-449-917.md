# #449 / #917 – Desktop-Notizenimport, 06.12.2026

## Prüfstand
GitHub-Release/Assetliste neu gelesen: v2.0.34 veröffentlicht 05.12.2026 10:18:36 UTC, `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`: Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 (Beta-Produktlinien). Notes 1.0.22 unter v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, Notes-Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. Store öffentlich laut #113; F-Droid/Play und signierte Store-Binärdatei nicht neu unabhängig geprüft. Main `b82cff8eb34cfdd4903ee2d8af20e3cbe69e1c96`, keine offenen PRs bei Beginn. AGENTS, ARBEITSSTAND, #113/#128/#691 und Fachthreads gelesen. #449 und #917 vor Kommentierung ohne Kommentare; keine konkurrierende Implementierung.

## #449
Quelle: #445, Originalfix 1163fdf58423a6ff15b5da7e4f8b8101dff1b716, vier Produkt-Hunks je Desktopquelle. Auf beiden Pins jeweils 4/4 vollständige Postimages pro Datei vorhanden, insgesamt 16/16. Die Tests note-import-attachments.js (Windows-Testpfad nutzt beide Weboberflächen) sind auf Tag und main blobidentisch 55f16b0a191248d3d2443c16def75437465b21ae. Gegen Originalblob 6811d2659dcfef9fd3be02e2100519900fa074d6 keine alte Zeile entfernt, neu ausschließlich Laden von normative-timezones.js. Kein neuer Lauf unveränderter DOM-Tests.

### Neu erkannte Abnahmelücke
Der frühere Test erzeugt PNG/PDF und übergibt Anhangslisten direkt an App.importErgebnis, nicht über einen nativen Dateiparser. Die normale Lotus-CSV-Ausgabe (Linux _lotus_notizen; Windows ExchangeCodec.ParseLotusCsv) erzeugt nur Titel/Text. OR6 erzeugt Titel/Text/UID, meldet ausdrücklich nicht übertragene Anhänge. ZIP sammelt die unterstützten Dateiformate und erfindet keine Anhänge. Windows BridgeDispatcher delegiert an ExchangeCodec.ParseImport und meldet das Ergebnis an App.importErgebnis. 12 statische Textbedingungen pro Pin (Linux Dispatcher 3, Linux OR6 2, Windows Exchange 3, Windows OR6 2, Windows Bridge 2) alle bestätigt. Dies belegt die Grenze dieser konkreten Pfade, nicht die Unmöglichkeit sämtlicher denkbarer Import-/Restore-/Sync-Wege. Kein neuer Produktfehler aus einem nicht unterstützten Format behauptet.

| Datei | Release-Blob | main-Blob |
| --- | --- | --- |
| magnolie-organizer/web/anwendung.js | f61b99afa2011f57b0d504378ef008bb3cbe2bd3 | 3f2420aaedaf2c09973a8ae5ed0c4ce3ad7f587e |
| magnolie-organizer-windows/app/web/anwendung.js | 234660842c215f55f3374da28e3821bf12de8b7f | 78b24898c9c254d19c5447cb1540ac8a271a9031 |
| magnolie-organizer/bin/magnolie-organizer | d7ba4fe35bd69e484597151c8bbd1ad126caccba | 6156217d05807419231716e7e8bbea70be6b8a06 |
| magnolie-organizer/bin/magnolie_or6.py | fe9b2c35d82253d720d9654e7d63efa33cc02e8e | fe9b2c35d82253d720d9654e7d63efa33cc02e8e |
| magnolie-organizer-windows/ExchangeCodec.cs | 94cd39abe53ca3afa663af3c1dd36d2af9ec946b | 94cd39abe53ca3afa663af3c1dd36d2af9ec946b |
| magnolie-organizer-windows/Or6Codec.cs | 100ebf56638e86f800a28e214f14cbf9c74c6c6d | 100ebf56638e86f800a28e214f14cbf9c74c6c6d |
| magnolie-organizer-windows/BridgeDispatcher.cs | 90176f1c06d53db5d32e7c4a90b02f84ed1bef22 | 6eb734b484afc101a58a8e6397e12dc1ead77926 |

Nächster Schritt: tatsächlichen unterstützten Eingabeweg belegen, der beide gültigen unterschiedlichen Anhangsdatensätze an die gemeinsame Merge-Methode übergibt, dann native Dateiauswahl, SaveACK, Prozessneustart und Bytevergleich. Wenn kein solcher normaler Dateipfad vorhanden ist, kontrollierten nativen Brücken-/Speicher-/Neustarttest und tatsächliche Dateiauswahl am Anhangsdialog getrennt belegen; den Brückenfall nicht als unterstützten Importformatnachweis ausgeben. Keine neue Importformatfunktion ohne belegte Notwendigkeit. Abbruch, Einzel-/Gesamtgrenze, gleiches Byteprofil mit anderen IDs und Bestand unverändert halten.
[Issue #449](https://github.com/maik3531/Magnolie-Organizer/issues/449#issuecomment-7466064430).

## #917 / #912
Bestehender Methodenpatch blob e3411b3f24e97e6b81da7be8f2e0fcb492454687 auf allen vier vollständigen Dateien vorwärts/rückwärts textuell geprüft: je exakt ein Vorbild, kein Nachbild vor Anwendung, Nachbild danach vorhanden, Rückwärtsersetzung stellt gesamte Datei exakt wieder her. Kein git-apply-Lauf, keine neue Methode ausgeführt. Öffentliche main- und Release-Quellen enthalten weiter den Trennzeichenschlüssel; private Codex-Lieferung 25174ec59 und native Linux-Prüfung laut #912 sind davon getrennt. Bestehenden Patch nicht doppeln. Windows-Folgepaket mit integrierter Korrektur abnehmen; #449 separat.
[Issue #917](https://github.com/maik3531/Magnolie-Organizer/issues/917#issuecomment-7466067880).

## Grenzen
Linux-System: Xvfb und Node vorhanden, beide Python-Umgebungen ohne gi, jsdom fehlt, dotnet nicht vorhanden, kein installiertes Magnolie-Programm, kein Windows/WebView2; curl api.github.com liefert DNS-Fehler. GitHub-Connector konnte Releases, Quellen und Issues lesen. Keine native Dateiauswahl, keine persönliche Datei, kein neuer SaveACK, keine Laufzeittests; historische DOM-/Codex-Belege nicht als neu ausgeführt. Kein neuer Produktpatch, kein main-Merge, kein Release, keine Issue-Schließung.
