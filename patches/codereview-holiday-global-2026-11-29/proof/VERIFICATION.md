# Prüfnachweis — Länder, Regionen und Festidentitäten #860

## Aktueller Stand

Die lokalen Quellen-/Integrationsprüfungen sind abgeschlossen. Der Reviewzweig
wird mit einem isolierten Vier-Job-Workflow zur nativen Kompilierung und
Ausführung gesichert. **Native CI-Ergebnisse sind in dieser ersten Sicherung
noch offen** und werden nach den tatsächlichen Läufen ergänzt.

Die verbindlichen Nutzerregeln und konkreten Fortsetzungsschritte stehen in
[Issue #860, Kommentar 7262152154](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7262152154).

## Bytebindung

- Produktbasis: `8b319a8fa90a59f3124554b5275a3b340b1cdc62`.
- Produktpatch SHA-256: `1a5188250a8eebc91815b3be763d3a98767f8789711c4f3dee750e81f1fd7de2`.
- Geänderte Produktdateien: 102.
- Kanonischer Feiertagskatalog SHA-256: `c34a78429f1fdd8747b5752642831d9921be05dc8f88f86ab52aef5c5e9464b2`.
- Getrennte Festidentitäten SHA-256: `5bbd8dbc910feaeecb8287877bbddfceade7e05299a1212c8da20010c1ee45aa`.

Der lokale Vorwärts-/Rückwärtslauf des Patches stellte sämtliche Resultatbytes
anhand des Manifests fest und hinterließ wieder die saubere Basis.

## Tatsächlich bestandene lokale Prüfungen

| Prüfung | Ergebnis |
|---|---:|
| Globale Python-Scope-Matrix | 13/13; 254 echte Antworten, 36 Profile, 91 Scopes |
| Globale Desktop-Websuite | 240/240, beide vollständigen Skripte |
| Gemeinsame kulturelle Festidentitäten | 110/110, 71 Kalender-/52 Festländer, 20 UI-Sprachen |
| Bestehende Cache-Fälle | 184/184 |
| Anzeige, Semantik und Export | 90/90 |
| Provider-Coverage-Vertrag | 40/40 |
| Tatsächlicher MCP-/SaveACK-Pfad | 32/32 |
| Bestehende Appearance-Suiten | Modell, UI mit 40 Locale/Edition-Läufen, DE/AT und Kataloge bestanden |
| Vier Quellenpakete | Vollberichte und ausdrücklich getrennte öffentliche Faktenmodi bestanden |
| Festregistry-Reproduktion | Bytegleich; 35 enthaltene lizenzierte Original-API-Antworten hashgeprüft |
| Mac-/Tablet-Projektion | Festregeln und Quellenhinweise bytegleich übernommen |

Die acht CN-/DK-/NO-Regressionsfälle sind Bestandteil der 240 globalen Webfälle
und werden nicht als zusätzlicher Gesamtumfang doppelt gezählt. Die früheren
jsdom-Heapabbrüche wurden durch Freigabe geschlossener Fenster zwischen Fällen
behoben; dieselben Assertions liefen danach vollständig durch.

## Aussagegrenzen

Öffentliche Faktenprüfungen ohne Regierungs-/Kirchen-/Kultur-Originaldateien
beweisen keine neue Prüfung dieser Originalbytes. Die lokalen Vollberichte sind
separat gebunden. Nur die ausdrücklich unter ODbL veröffentlichten
OpenHolidays-JSON-Belege werden als solche im Kulturpaket mitgeliefert.

Kompilierung, Service-/Hostprüfung und Quellenprojektion ersetzen keine
installierte GUI-, Geräte- oder Paketabnahme. Der optionale Swift-Live-HTTP-Test
bleibt ein eigener, opt-in begrenzter Prüffall. Der Reviewzweig gibt keine
Produkt-main-Übernahme und kein Release frei.
