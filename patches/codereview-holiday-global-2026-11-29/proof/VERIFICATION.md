# Prüfnachweis — Länder, Regionen und Festidentitäten #860

## Aktueller Stand

Der erste [Vier-Job-Lauf `46307414596`](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46307414596)
auf Reviewcommit `2c0d75fa8f8487d79b1b40f33e1a17902f35f85f` ist abgeschlossen:
Desktop/C#, Kotlin und Swift bestanden. Der Windows-Setup-Host scheiterte bei
der Formkompilierung mit `CS0103`, weil seine isolierte Quellenliste die beiden
inzwischen benötigten `TimeZoneManagement`-Methoden nicht enthielt. Die
[archivierten Ergebnis- und Quellbindungen](ci/46307414596/ci-summary-46307414596.json)
binden alle 102 damaligen Produktdateien in allen vier Jobs.

Der Folgepatch ergänzt den tatsächlichen Methodenquelltext im Prüfhost und
korrigiert die betroffenen Handbuchabschnitte. Ein neuer Lauf auf den endgültigen
Patchbytes steht in dieser Sicherung noch aus. Der Fehler wurde nicht durch
Entfernen von Prüfaussagen oder Nachbildung der Zeitzonenfunktionen übergangen.

Die verbindlichen Nutzerregeln und konkreten Fortsetzungsschritte stehen in
[Issue #860, Kommentar 7262152154](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7262152154).

## Bytebindung

- Produktbasis: `8b319a8fa90a59f3124554b5275a3b340b1cdc62`.
- Produktpatch SHA-256: `8fe7a7ca6e97d04527497ab473057d6db566580864169d962e384cea0eeeb6da`.
- Geänderte Produktdateien: 125.
- Kanonischer Feiertagskatalog SHA-256: `c34a78429f1fdd8747b5752642831d9921be05dc8f88f86ab52aef5c5e9464b2`.
- Getrennte Festidentitäten SHA-256: `5bbd8dbc910feaeecb8287877bbddfceade7e05299a1212c8da20010c1ee45aa`.

Der lokale Vorwärts-/Rückwärtslauf des Patches stellte sämtliche Resultatbytes
anhand des Manifests fest und hinterließ wieder die saubere Basis.

## Tatsächlich bestandene lokale Prüfungen

| Prüfung | Ergebnis |
|---|---:|
| Globale Python-Scope-Matrix | 13/13; 254 echte Produktantworten aus eingebetteten Kalenderdaten (keine 254 Live-HTTP-Abrufe), 36 Profile, 91 Scopes |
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

## Tatsächlicher erster CI-Lauf

| Prüfbereich | Ergebnis auf `2c0d75fa` |
|---|---|
| Desktop/Python | 83/83; Web- und Quellprüfungen bestanden |
| C#-Provider und Schulgruppen | 101/101 und 90/90; SDK 8.0.428, Laufzeit 8.0.34 |
| Tablet-Service | 45/45 Kotlin/JUnit, kein ausgelassener Fall |
| macOS-Service | 35 XCTest-Fälle bestanden, nur der ausdrücklich optionale Live-HTTP-Fall ausgelassen; macOS 15.8.2 ARM64, Swift 6.1.2 |
| Windows-Einrichtungszustand | Lebenszyklus, gebundene Zustimmung, atomarer Neustart und 20 Sprachkataloge bestanden |
| Windows-Form/Provider | Formkompilierung an fehlender Hostabhängigkeit gescheitert; anschließender Providerteil noch nicht abgeschlossen |

Die vollständige Ergebniszählung, Quellenhashes und Artefaktlinks sind im
archivierten JSON enthalten. Die kurzlebigen Actions-Artefakte sind zusätzlich
mit Digest und Ablaufdatum benannt; die zusammengefassten Ergebnis- und
Quellbindungen verbleiben hier im Repository.

Der Windows-Formhost verwendet Roslyn und die .NET-Laufzeit des vorhandenen
PowerShell sowie explizite WindowsDesktop-8-Referenzen. Die allgemeine Ausgabe
von `dotnet --info` mit SDK 11.0.100 ist kein Nachweis eines .NET-8-Produktbaus.
Der separate C#-Providerjob wählt SDK 8.0.428 ausdrücklich und führt auf 8.0.34
aus. Ein installierter WinForms-Dialog wird in keinem dieser Schritte bedient.

## Aussagegrenzen

Öffentliche Faktenprüfungen ohne Regierungs-/Kirchen-/Kultur-Originaldateien
beweisen keine neue Prüfung dieser Originalbytes. Die lokalen Vollberichte sind
separat gebunden. Nur die ausdrücklich unter ODbL veröffentlichten
OpenHolidays-JSON-Belege werden als solche im Kulturpaket mitgeliefert.

Kompilierung, Service-/Hostprüfung und Quellenprojektion ersetzen keine
installierte GUI-, Geräte- oder Paketabnahme. Der optionale Swift-Live-HTTP-Test
bleibt ein eigener, opt-in begrenzter Prüffall. Der Reviewzweig gibt keine
Produkt-main-Übernahme und kein Release frei.
