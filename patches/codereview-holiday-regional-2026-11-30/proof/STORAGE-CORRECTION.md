# Zulässige Ablage der regionalen Patchlieferung

Die zusätzliche Repository-Prüfung
[Release storage guard 46357786426](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46357786426)
hat den einzelnen Produktpatch auf Reviewcommit
`4e9c7d4d18312d222e9d7475202cde81a447a81b` zurückgewiesen:
8.119.788 Byte überschreiten die bestehende Gitblob-Grenze von 5.242.880 Byte.
Der [erhaltene Originalbericht](storage/46357786426/summary.json) nennt genau
diese Verletzung. Er prüfte nur `33740c1b` bis `4e9c7d4d`; er bescheinigte
keinen vollständigen früheren Reviewverlauf. Drei nachfolgende Storage-Gates
wurden übersprungen, der getrennte Windows-Update-Job bestand.

## Saubere Ausgangsbasis und vollständiger Prüfumfang

Der neue Lieferzweig `review/holiday-regional-860-20261130` beginnt auf
`4c011edcf74c1d8fcb3631e85ce01ca9f087d0ce`, vor den regionalen Zwischencommits
mit zu großer Patchdatei beziehungsweise Quellen-ZIP. Nach regulärem Abruf der
vollständigen Gitgeschichte bestätigte das unveränderte Prüfprogramm den Bereich
von Produkt-main `8b319a8fa90a59f3124554b5275a3b340b1cdc62` bis zu dieser
Reviewbasis: fünf Commits, 243 Einträge, keine Verletzung
([Basisnachweis](storage/clean-review-base.json)).

Der neue Gitbaum enthält die geprüften Quellen und Belege mit zulässiger
Dateiaufteilung. Die problematischen regionalen Zwischencommits werden nicht
in seine Abstammung übernommen. Der bisherige Reviewzweig und die tatsächlichen
älteren CI-Belege bleiben erhalten. Es erfolgt weder ein Force-Push noch eine
Änderung des Produkt-main. Die neue Branch-Prüfung verwendet wieder den echten
Standardzweig als Basis und prüft sämtliche neu eingeführten Commits.

## Identischer Produktpatch als vollständige Teilpatches

| Teil | Bytezahl | Vollständige Produktdatei-Diffs |
| --- | ---: | ---: |
| `product-regional-expansion-860.part-01.patch` | 989.427 | 51 |
| `product-regional-expansion-860.part-02.patch` | 4.145.125 | 11 |
| `product-regional-expansion-860.part-03.patch` | 2.985.236 | 112 |

Alle Teile enden an vollständigen Dateidiffs und bleiben unter 4 MiB. Ihre
Verkettung ist bytegleich zum bereits geprüften Produktpatch:
`8ba24948fc37f95989c742a4d43c7af5ac1074ceb72eaf411268488ea1fc8f2d`,
174 unveränderte Produktdateien. Der Gesamtpatch wird nur als lokale beziehungsweise
CI-Arbeitsdatei erzeugt; er wird nicht erneut als übergroßer Gitblob geliefert.

Der neue Standardbibliotheks-Materialisierer prüft die ausdrücklich geordneten
Teile, sicheren Dateinamen, exakten Größen, jeden Teilhash, den Gesamthash sowie
alle Dateidiff-Grenzen gegen das Produktmanifest. Eine vorhandene Gesamtdatei
wird nur wiederverwendet, wenn ihre Bytes identisch sind. Der Workflow führt
diesen Schritt vor jeder seiner vier vorhandenen Patchanwendungen aus; die
anschließenden Quellhash-, Compiler-, Produkt-, Export- und Handbuchprüfungen
bleiben erhalten.

## Originalantworten als lesbare JSON-Quelldateien

Die vorhandene Repository-Regel verbietet außerdem neu eingeführte Archivpfade.
Die 142 OpenHolidays-Originalantworten liegen daher unmittelbar unter
`sources/openholidays/raw/`. Sie umfassen insgesamt 2.585.448 Byte; die größte
Datei hat 659.418 Byte. Jede Datei stimmt bytegleich mit dem ursprünglichen
Antwortmanifest und der vorherigen lokalen ZIP überein. Die ZIP wird nicht in
den neuen Gitbaum übernommen; sie wird weder umbenannt noch kodiert abgelegt.

Das ursprüngliche Antwortmanifest bleibt unverändert:
`8c2b83f837e1c903666088cc4376fd8dbd38e09ce68da475dc5fc57974d2f2bd`.
Builder und Verifier lesen nun die direkten Originaldateien, prüfen die genaue
Dateimenge sowie ihre Größen und Hashes und reproduzieren dieselbe Registry
und Verfügbarkeitsinventur. Die 71-Länder-Abdeckungsinventur bleibt bytegleich.
Fehlende Originale, veränderte Antwortbytes und zusätzliche JSON-Dateien werden
in gezielten Gegenproben zurückgewiesen. Lizenz- und Quellenangaben bleiben
beim Datenpaket erhalten.

Die Storage-Regeln, ihre Grenzen und das Prüfprogramm wurden nicht geändert.
Der aktuelle vollständige CI- und Guard-Nachweis wird nach tatsächlichem
Abschluss im [Prüfbericht](VERIFICATION.md) an die endgültige Lieferung gebunden.
