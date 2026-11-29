# Prüfnachweis — Länder, Regionen und Festidentitäten #860

## Aktueller Stand

**Die abgegrenzte Patchübergabe ist vollständig geprüft.** Der abschließende
[CI-Lauf `46312169927`](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46312169927) auf Reviewcommit `757dcd449c510b401487cbfe37ae84b3cca330ae`
bestand alle vier Jobs. Jeder Job wendete denselben Produktpatch an und
bestätigte sämtliche 127 resultierenden Quelldateien gegen das Manifest.
Der [dauerhafte Ergebnisnachweis](ci/46312169927/ci-summary-46312169927.json) enthält
Joblinks, Toolchains, genaue Testzahlen, Quellbindungen und Artefakt-Digests.

| Prüfbereich | Tatsächliches Ergebnis |
|---|---|
| Desktop, Python und C# | 83 Python-Fälle; C# 101/101 und Schulgruppen 90/90; alle Kalender-Websuiten bestanden |
| Kalender- und Festmotive | Globale Websuite 240/240; kulturelle Motive 110/110; regionale Bestandsgegenproben bestanden |
| Tablet-Service | 45/45 Kotlin/JUnit-Fälle, kein ausgelassener Fall |
| macOS-Service | 35 XCTest-Fälle bestanden; ein ausdrücklich optionaler Live-HTTP-Fall ausgelassen |
| Windows-Setup | Tatsächliche Form kompiliert; Einrichtungszustand, atomarer Neustart, 20 Sprachkataloge und Offline-Providerprüfung bestanden |
| Vollständiges Handbuch | Neun Katalogtests; 20 Sprachen und beide Plattformvarianten; vollständiger Webtest mit 170 englischen und 170 deutschen Seiten bestanden |

Die regulär erzeugten QR-Bauassets sind bytegleich zur kanonischen Datei.
Die fehlende SVG-Bauabhängigkeit ist im Prüfjob und in den Debian-
Bauabhängigkeiten behoben. Die älteren fehlgeschlagenen Läufe sind weiter unten
mit ihrer konkreten Ursache und Korrektur unverfälscht dokumentiert.

Die verbindlichen Nutzerregeln und konkreten Fortsetzungsschritte stehen in
[Issue #860, Kommentar 7262152154](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7262152154).

## Bytebindung

- Produktbasis: `8b319a8fa90a59f3124554b5275a3b340b1cdc62`.
- Produktpatch SHA-256: `bba85c596c8b63c8a6fba372cdea2efe4a16de212919fa404f57bd2874e2b815`.
- Geänderte Produktdateien: 127.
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

## Zweiter CI-Lauf und begrenzte Bauvorbereitung

Der [Lauf `46309638472`](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46309638472)
auf `3f7e94c4e04c6ce8938d3f7d7399e931e9305608` bestätigt alle 125 Produktdateien
der damaligen Patchfassung `8fe7a7ca6e97d04527497ab473057d6db566580864169d962e384cea0eeeb6da`. Windows-Setup, Kotlin und Swift bestanden,
ebenso sämtliche Desktop-Kalender-/Providerprüfungen, 19 Handbuchkataloge,
20 Websprachen und alle neun Handbuch-Pythontests. Der vollständige
Handbuch-Webtest scheiterte beim Bytevergleich der erzeugten QR-Metadaten.
Der [vollständige Ergebnisstand](ci/46309638472/ci-summary-46309638472.json)
bleibt ausdrücklich als fehlgeschlagener Gesamtlauf erhalten.

Im regulären Debian-Bau erzeugt `magnolie-handbuch/debian/rules` unter
`override_dh_auto_build` die `mobile-downloads.js` mit dem vorhandenen
`mobile_downloads_erzeugen.py` vor den Tests. Diese Vorbereitung fehlte im
neuen Reviewjob. Der Workflow ergänzt genau diesen vorhandenen Bauschritt und
verwendet die reguläre Handbuch-Testzeitzone `Europe/Berlin`. Generator und
JSON-Metadaten bleiben unverändert; ihre Hashes sowie alter und neu erzeugter
Ausgabehash werden gesichert. Der bestehende Bytevergleich bleibt bestehen.

Commit `193cd6257bb31f1c20acb7d8889e73939da97223` ändert ausschließlich diesen
Prüfworkflow. Produktpatch, Manifest und sämtliche 125 Produktresultate sind
gegenüber `3f7e94c4` bytegleich. Es wurden keine Produktdaten, QR-Adressen oder
Prüfaussagen geändert.

## SVG-Bauabhängigkeit und vollständige lokale Handbuchprüfung

Im [Lauf `46310448643`](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46310448643)
war die QR-Erzeugung enthalten, aber die Katalogprüfung meldete anschließend
`Handbook source missing from POT`. Der unverfälschte
[Nachweis](ci/46310448643/ci-summary-46310448643.json) dokumentiert diese
Prüfhürde; pytest und Webtest liefen darin noch nicht. Alle Kalenderprüfungen
und die übrigen drei Jobs bestanden weiterhin.

Die lokale [Renderer-Gegenprobe](local/handbook/qr-renderer-comparison.json)
mit qrcode 8.2 reproduzierte den Fehler genau: Ohne `lxml` enthält jedes QR-SVG
ein zusätzliches Leerzeichen vor `/>`. Dadurch wächst die erzeugte Metadatendatei von
44.735 auf 44.743 Bytes und ändert einen darin enthaltenen Gettext-Quellschlüssel.
Mit lxml 6.1.1 entsteht die kanonische Repository-Ausgabe bytegleich
(SHA-256 `57d6c5eaf51d6aa01b2e116fbbf2d0dcd2ddf50450cb9e85d72745030c003404`).
Der [Quellvergleich](local/handbook/pot-source-coverage.json) enthält alle
431 Quelltexte in der Vorlage mit 465 Einträgen.

Der unveränderte vollständige Handbuchtest bestand lokal in 350,928 Sekunden:
20 Sprachen, beide Plattformvarianten, Notes-Navigation, redaktionelle
Gegenprobe sowie 170 englische und 170 deutsche Seiten. Alle neun
Katalogtests bestanden. [Ergebnis und 31 gebundene Quellen](local/handbook/summary.json).
Die ursprünglichen 125 Produktdateien blieben bei diesem Lauf unverändert.

Der endgültige Produktpatch ergänzt zusätzlich `python3-lxml` in den Debian-
Bauabhängigkeiten sowie den entsprechenden Hinweis im Quellpaket-README:
127 geänderte Produktdateien. Der QR-Generator, sämtliche Übersetzungen und
Kalenderdaten werden für diese Baukorrektur nicht geändert. Der CI-Workflow
installiert `lxml` ausdrücklich und prüft die kanonischen QR-Bytes schon vor
der Katalogprüfung. Der vollständige Lauf auf dem abschließenden Patch ist mit
CI `46312169927` erfolgreich abgeschlossen; siehe den aktuellen Stand oben.

## Aussagegrenzen

Öffentliche Faktenprüfungen ohne Regierungs-/Kirchen-/Kultur-Originaldateien
beweisen keine neue Prüfung dieser Originalbytes. Die lokalen Vollberichte sind
separat gebunden. Nur die ausdrücklich unter ODbL veröffentlichten
OpenHolidays-JSON-Belege werden als solche im Kulturpaket mitgeliefert.

Kompilierung, Service-/Hostprüfung und Quellenprojektion ersetzen keine
installierte GUI-, Geräte- oder Paketabnahme. Der optionale Swift-Live-HTTP-Test
bleibt ein eigener, opt-in begrenzter Prüffall. Der Reviewzweig gibt keine
Produkt-main-Übernahme und kein Release frei.
