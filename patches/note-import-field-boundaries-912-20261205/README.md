# #912 – Notizenimport, eindeutige Titel-/Textgrenzen

Basis main f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7, Release v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a. Zwei unterschiedliche Notizen mit Pipe an verschiedenen Feldpositionen kollidieren im bisherigen Schlüssel. JSON.stringify auf einem Array der zwei bereits kanonisierten Strings erhält Feldgrenzen ohne Änderung der Normalisierungs-/Anhangspolitik. Zwei Zeilen pro Desktopquelle geändert. Keine Änderung der Synchronisationsregeln.

## Prüfung

Je 8/15 vorher und 15/15 nachher in vier Quellkontexten, 60 Prüffälle je Variante. Originale Methoden mergeNotizen, kanonischerText, saubereNotizAnhaenge, ersteZeile aus den Quellblobs ausgeführt; ID, Datum, HTML-/UI-Funktionen kontrolliert ersetzt. Positiv-/Negativkontrollen einschließlich gleicher normalisierter Texte, Anhangsnamen, IDs, ungültiger Anhangsliste, Bestandsschutz und Sonderzeichen. Anhänge sind synthetische Testdaten für den Vergleich, kein Dateidekodiertest. JSON-Ergebnisse in results.json. Patchhunks auf vollständiger main-Quelle exakt vorwärts und rückwärts angewandt; kein git apply in Checkout. Das Node-Skript reproduziert den Methodenlauf mit den ursprünglichen Quellen, wurde hier in V8 statt Node-CLI ausgeführt.

Native Dateiauswahl, DOM-Import, Portprojektion, verschlüsselte Speicherung/SaveACK/Wiederöffnung und installierte Pakete offen. Keine realen Nutzerdaten geändert. Keine Aussage über Häufigkeit; bereits übersprungene Notizen können nur aus der ursprünglichen Quelle erneut importiert werden. Keine Produkt-main-Übernahme oder Veröffentlichung.
