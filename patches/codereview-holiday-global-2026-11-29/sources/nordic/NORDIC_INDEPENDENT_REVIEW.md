# Unabhängige Gegenprüfung des Nordic-Kalender-Shards

Prüfdatum: 29. November 2026. Gegenstand: `catalog-shard.json`, ausschließlich gelesen. Die öffentliche Skriptkopie hat angepasste relative Pfade und den expliziten Faktenmodus `--without-captures`; diese Anpassungen ändern keine Kalenderdaten. Die hier beiliegenden Voll-/Faktenberichte wurden mit genau diesen öffentlichen Skripten neu erzeugt. Weder die ursprünglichen Nordic-Quelldaten noch Produktdateien wurden verändert.

## Ergebnis

**Die 90 Datumszeilen sind unverändert bestätigt; eine wichtige Integrationskorrektur an der Vollständigkeitsfreigabe ist berücksichtigt.** Die vier besonders angefragten Datumsfälle stimmen mit den lokal gesicherten amtlichen Originalquellen überein: dänische Feiertage gegenüber Banktagen, zwei norwegische Feiertagsnamen am 17. Mai 2027, der Unterschied zwischen Oslo GR und VGS am Wahltag sowie die einschließlich angegebenen Feriengrenzen in Vejle.

Die ursprüngliche Gegenprüfung hatte die Public-Coverage auch auf den Schulbereichscodes akzeptiert. Das anschließende Integrationsreview fand darin eine zu breite Ersetzungsberechtigung: Eine vollständige Liste nationaler Feiertage beweist nicht, dass lokal importierte öffentliche Ergänzungen in `DK-VEJLE`, `NO-OSLO-GR` oder `NO-OSLO-VGS` vollständig erfasst sind. Bei einer Jahresersetzung hätten solche regionalen Ergänzungen gelöscht werden können. Der korrigierte Nordic-Builder zertifiziert deshalb ausschließlich den nationalen leeren Scope: `publicCoverage: {"": [2026, 2027]}`. Für die drei Schulbereiche wird keine Public-Ersetzungsberechtigung mehr erteilt. Der unabhängige Prüfer verlangt jetzt genau diese Beschränkung und erkennt jeden Wiedereintrag einer der drei regionalen Coverage-Maps als Regression. Das ist eine Korrektur der Integrationsmetadaten, keine Änderung der Feiertags- oder Ferienzeitpunkte.

Der separate Prüfer importiert den Nordic-Generator nicht. Er vergleicht unabhängig geprüfte Datums- und Geltungsbereichsfakten und liest im vollständigen Modus die tatsächlichen Vejle-HTML-Tabellen erneut ein. Zusätzlich prüft er die relevanten Originalaussagen der norwegischen Gesetze, der Zentralbanken und des Oslo-Schulkalenders. Die beiden dänischen Gesetzes-PDFs wurden in der Gegenprüfung inhaltlich gelesen; ihre Originalbytes werden vom Prüfer über SHA-256 und Dateigröße gesichert. Die übrigen Prüfungen laufen ausschließlich mit der Python-Standardbibliothek.

| Gegenstand | Geprüfte Umsetzung | Ergebnis |
|---|---|---|
| Dänemark 2026/2027 | Je zehn benannte gesetzliche Feiertage; keine automatischen Montagsersetzungen | Bestätigt |
| Dänische Banktage | Je vier zusätzliche Banktage, `providerType: Bank` | Bestätigt, keine gesetzlichen Volltagfeiertage |
| Norwegen 2026/2027 | Je zwölf gesetzliche Feiertagsnamen; 2027 elf verschiedene Daten | Bestätigt |
| Norwegen 17.05.2027 | Verfassungstag und Pfingstmontag auf demselben Montag | Bestätigt; ein Kalendertag, keine Verschiebung auf den 18.05. |
| Vejle | 14 veröffentlichte Ferienintervalle 2026–2028, beide Grenzen eingeschlossen | Bestätigt; ausschließlich `DK-VEJLE` |
| Oslo GR | 17 veröffentlichte bzw. aus belegten Schulgrenzen abgeleitete Intervalle | Bestätigt |
| Oslo VGS | 16 gemeinsame Intervalle; kein pauschaler Wahltagsurlaub | Bestätigt |
| Oslo Schulbeginn/-ende | Fünf separate Kalendermerker | Bestätigt; keine Ferientage |
| Öffentliche Jahresersetzung | Nur der nationale leere Scope ist vollständig zertifiziert | Korrigiert und gegen jede der drei Schulregionen abgesichert |
| Vollständigkeitszusage Schule | `schoolCoverage: {}` in beiden Profilen | Korrekt; positive verfügbare Jahre sind keine landesweite Jahresvollständigkeit |

## Dänemark: gesetzliche Feiertage und Banktage

Das Gesetz Nr. 214 vom 6. März 2023 nennt in § 7 die zehn benannten Feiertage und legt in § 5 das Inkrafttreten zum 1. Januar 2024 fest. § 8 nimmt die Färöer und Grönland aus. Die zusätzliche Verordnung Nr. 270 schafft den Großen Bettag als Feiertag ausdrücklich zum 1. Januar 2024 ab. Der Shard enthält deshalb weder den früheren Termin am 1. Mai 2026 noch den früheren Termin am 23. April 2027 als gesetzlichen Feiertag. Er enthält ebenfalls keinen allgemeinen Feiertag am 1. Mai.

Die Nationalbank unterscheidet zusätzliche Bankschließungen von Wochenenden und Feiertagen. Der Tag nach Christi Himmelfahrt (15.05.2026 bzw. 07.05.2027), Verfassungstag am 5. Juni, Heiligabend und Silvester bleiben im Shard Bankhinweise. Die Schließregeln für den Einzelhandel an einzelnen dieser Termine sind keine Grundlage, alle Arbeitsplätze als gesetzlichen Volltagfeiertag zu behandeln.

Quellen: [Gesetz Nr. 214](https://www.retsinformation.dk/eli/lta/2023/214/pdf), [Verordnung Nr. 270](https://www.retsinformation.dk/eli/lta/2023/270/pdf), [Danmarks Nationalbank: Bank holidays](https://www.nationalbanken.dk/en/what-we-do/stable-prices-monetary-policy-and-the-danish-economy/bank-holidays).

## Norwegen: Überschneidung und Geltungsbereich

Das Helligdagsfred-Gesetz liefert die benannten kirchlichen Feiertage; der 1. und 17. Mai sind im eigenen Gesetz geregelt. Die Norges Bank nennt für den 17. Mai 2027 Verfassungstag und zweiten Pfingsttag zusammen. Die zwei öffentlichen Einträge sind deshalb inhaltlich richtig. Für eine Abwesenheits- oder Arbeitstageberechnung ist ihre Datumsmenge maßgeblich: **ein** ausgeschlossener Kalendertag. Ein Ersatzfeiertag am Dienstag, 18. Mai 2027, ist nicht belegt und wird nicht erzeugt.

Heiligabend wird nur als Bankschließtag geführt. Die im Helligdagsfred-Gesetz geregelte Feiertagsruhe ab 16 Uhr an bestimmten Vorabenden und die Ausnahmen für Verkaufsstellen begründen keinen allgemeinen ganztägigen Feiertag für sämtliche Beschäftigten. Gewöhnliche Sonntage sind ausdrücklich eine Frage des jeweiligen Arbeitswochenmodells; sie werden nicht als zusätzliche benannte Feiertagsdatensätze dupliziert.

Quellen: [Lovdata: Helligdagsfredloven](https://lovdata.no/nav/lov/1995-02-24-12), [Arbeidstilsynet: 1. og 17. mai](https://www.arbeidstilsynet.no/regelverk/lover/lov-om-1-og-17-mai/), [Norges Bank: Oppgjørsdager](https://www.norges-bank.no/tema/Norges-Banks-oppgjorssystem/Oppgjorsdager/).

## Schulen: ausschließlich lokal belegte Zeiträume

Die Vejle-Quelle erklärt beide Ferientabellen ausdrücklich als einschließlich der genannten Tage. Der unabhängige HTML-Parser findet genau dieselben 14 eindeutigen Intervalle wie der Shard. Die Sommerferien enden am 10.08.2026 bzw. 09.08.2027. Für Sommer 2028 ist nur der Beginn 24. Juni veröffentlicht; ein Endtag im August wird nicht erfunden. Die gesonderten Abschlussregeln für die neunte Klasse werden ebenfalls nicht als allgemeine Ferien hochgestuft.

In Oslo ist der 13.09.2027 ausschließlich für die öffentlichen Grund- und Sekundarstufe-I-Schulen frei. Die öffentlichen weiterführenden Schulen der Sekundarstufe II haben regulären Unterricht und wählen jeweils einen anderen freien Tag. Genau diese regionale Schulstufenwahl bildet der Shard ab: `NO-OSLO-GR` erhält den Wahltag, `NO-OSLO-VGS` nicht. Der VGS-Hinweis verlangt für den jeweils anders gewählten Tag einen lokalen Kalenderimport.

Die abgeleiteten Sommerferien schließen die offiziell genannten letzten und ersten Schultage aus: 19.06.–15.08.2027 zwischen dem 18. Juni und 16. August sowie 23.06.–20.08.2028 zwischen dem 22. Juni und 21. August. Die gesonderten Schulanfangs-/Schulschlussmerker bleiben `BackToSchool` bzw. `EndOfLessons`. AKS-Nachmittagsbetreuung, andere Kommunen und private Einrichtungen erhalten keine unzutreffende Geltungszusage.

Quellen: [Vejle: Ferier og andre fridage](https://www.vejle.dk/da/service-og-selvbetjening/borger/boern-skole-og-familie/skole-og-uddannelse/skoleliv/ferier-og-andre-fridage-i-skoleaaret/), [Oslo: Ferie og fridager i skolen](https://www.oslo.kommune.no/skole-og-utdanning/ferie-og-fridager-i-skolen).

## Technische Nachweise und verbleibende Integrationsbedingungen

`verify_nordic_independent.py` besteht im vollständigen Modus **9/9 Prüfgruppen**, einschließlich sämtlicher acht Originalhashes. Ohne Rohquellen bestehen sieben Faktengruppen; die zwei quellenbezogenen Gruppen werden ausdrücklich übersprungen und die Ausgabe lautet `source-byte verification not run (--without-captures)`. Die erzeugten JSON-Berichte binden den geprüften Katalog, das Quellmanifest und den Prüfer jeweils an ihren SHA-256-Hash. Der normale Vollmodus ohne bereitgestellte Originale schlägt ausdrücklich fehl; dieser Schutz wurde mit beiden öffentlichen Skripten geprüft und in `capture-mode-guard.json` festgehalten.

Sieben absichtlich erzeugte Gegenbeispiele wurden sämtlich erkannt: Banktag als gesetzlicher Feiertag, Wahltag auf VGS übertragen, Vejle-Sommerferien einen Tag verlängert, Pfingstmontag auf den 18. Mai verschoben sowie jeweils eine zu breite Public-Coverage-Freigabe für `DK-VEJLE`, `NO-OSLO-GR` und `NO-OSLO-VGS`. Nur temporäre Kopien wurden dafür verändert; das Original blieb unverändert. Die Ergebnisse liegen in `negative-control-results.json` und sind mit `check_negative_controls.py` reproduzierbar.

Die Produktintegration muss `providerType` berücksichtigen: `Bank`, `BackToSchool` und `EndOfLessons` dürfen weder Volltagfeiertage noch Ferienabzüge werden, auch wenn der allgemeinere `art`-Wert zu einer Feiertags- oder Schulkalenderkategorie gehört. Die Datumszählung muss über eine Menge erfolgen, damit der 17.05.2027 einmal zählt. Die allgemeine UI-Markierung `nationalOnly` steht nun auf `false`, weil die ausdrücklichen Quellen- und Schulbereichshinweise den tatsächlichen Geltungsbereich präziser beschreiben. Die nationale Public-Coverage darf beim Auswählen einer Schulregion nicht als Ersetzungsberechtigung für deren lokale Ergänzungen geerbt werden. Diese Gegenprüfung validiert den Quell-Shard und die expliziten Coverage-Metadaten; sie behauptet keinen eigenen UI- oder Laufzeittest der Produktintegration.

Reproduktion im öffentlichen Paketverzeichnis; den Archivpfad nur für die Vollprüfung durch den tatsächlichen lokalen Ordner mit den Originalen ersetzen:

```sh
python3 -B verify_nordic_independent.py --captures-root /path/to/local/nordic-source-archive
python3 -B verify_nordic_independent.py --without-captures
python3 -B check_negative_controls.py
python3 -B verify_public_package.py
```

Dieses Review-Paket enthält eigene Prüfprogramme, normalisierte Fakten und Hashmetadaten. Die fremden HTML-/PDF-Volltexte wurden weder kopiert noch zur Veröffentlichung freigegeben. Der tatsächliche Rohquellenbestand verbleibt im lokalen Nordic-Quellenverzeichnis; aus der amtlichen Herkunft wird keine pauschale Publikationslizenz abgeleitet.
