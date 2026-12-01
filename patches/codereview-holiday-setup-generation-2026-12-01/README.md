# #860: Setup-Ferienabruf an Auswahlgeneration binden

Basis: main 0ea2f431f06b4d7a3b6b2cd23dd35ccfa96d5cfb; beide Webblobs siehe results.log. **Abhängigkeit:** zuerst den Generationspatch aus [7314072893](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7314072893) anwenden. Setup schreibt direkt in ort statt über wendeOrtAuswahlDatenAn. Der verspätete SaveACK kann nach A→B→A oder Entfernen noch einen Abruf auslösen. Folgepatch erfasst direkte Änderungen an land/region/alleRegionen/ferien/setupFerienAbruf und prüft beim verzögerten Callback Buch, Settings-Objekt und Generation. Unveränderte Auswahl bleibt gültig.

- magnolie-organizer/web/anwendung.js: 3/9 → 9/9
- magnolie-organizer-windows/app/web/anwendung.js: 3/9 → 9/9

Tatsächliche extrahierte Produktfunktionen im JS-Isolat, kontrollierte SaveACK-Warteschlange, Setup- und Kalenderfixtures; A→B→A und Opt-out/in setzen den einmaligen Setup-Guard im Test gezielt zurück (kein Nachweis eines realen wiederholten Setup-Durchlaufs). Keine echte native Speicherbestätigung, keine vollständige GUI, keine installierte Abnahme, kein CI-Lauf. Vorwärts-/Rückwärts-Textpatch bytegleich; git apply nicht ausgeführt. Keine Produkt-main-Übernahme. Expliziter persistenter Schulbereich, native Brücken, Quellenfreigaben, Cache/Altbestand und alle 71 Länder bleiben offen.
