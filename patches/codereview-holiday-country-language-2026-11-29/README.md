# #860: Ferien, Feiertage, Länder und Sprachen – ergänzte Reviewpatches

Stand: 29. November 2026. Fortsetzung des ausdrücklich beauftragten Länder-/Sprachaudits in [Issue #860](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7253042394).

## Ergebnis und Übergabe

Die technische Gegenprüfung umfasst **alle 20 Oberflächensprachen, alle zwölf derzeit auswählbaren Kalenderländer und 69 angebotene Regionen beziehungsweise Schulgruppen**. Für 2026 und 2027 wurden 48 echte Anbieterantworten aufgezeichnet; die Matrix enthält 138 Region/Jahr-Kombinationen. Alle Antworten hatten HTTP 200, dennoch fehlen mehrere veröffentlichte Jahres-/Gebietsbestände. Es wird deshalb ausdrücklich **keine vollständige amtliche Einzelprüfung aller Termine** behauptet.

Zwei getrennte, konkrete Patches ergänzen die bisherigen Arbeiten:

| Datei | Ziel und Inhalt |
|---|---|
| [product-followup-860.patch](product-followup-860.patch) | Magnolie-Produkt: vier native Sprach-/Metadatenadapter, gemeinsamer Desktopimport, Anzeige, Speicherung, Übersetzungen und Regressionstests. |
| [provider-reunion-mayotte/reunion-mayotte-school-860.patch](provider-reunion-mayotte/reunion-mayotte-school-860.patch) | OpenHolidays-Datenquelle: fünf bestätigte Korrekturen mit erhaltenen UUIDs und fünf neue Mayotte-Ferienperioden. |

Der Reviewzweig enthält die Patches und Belege. Er übernimmt keine Produktänderungen nach `main`, veröffentlicht keine Pakete und schaltet keine bisher blockierten Anbietergebiete frei. Die vorhandenen PL-, CZ- und französischen Gebietspatches bleiben erhalten. Es wurde kein neues Issue angelegt.

## 1. Produktänderungen

### Namen in der gewählten Sprache

Python, C#, Swift und Kotlin verwenden jetzt dieselbe Auswahl: gewünschte Namenssprache, danach Englisch, danach der erste tatsächlich vorhandene, nicht leere Name. Localevarianten wie `fr-FR` und `pt_BR` werden normalisiert. Bislang wurde weitgehend nur Deutsch oder Englisch angefordert.

Der aktuelle Anbieter kennt elf der zwanzig UI-Sprachen: BE, CS, DE, EN, ES, FR, IT, NL, PL, PT und RU. Bei den übrigen neun wird Englisch angefordert. **Ein vorhandener Sprachcode garantiert keine Übersetzung jedes einzelnen Termins.** Die Sprache wählt kein Land aus. Die zwölf Produktländer und weitere Anbieter-/Sprachzuordnungen stehen in der [vollständigen Matrix](coverage/coverage-matrix.md).

### Bedeutung der Termine erhalten

Alle vier nativen Adapter erhalten zusätzlich `providerType`, `temporalScope` und den lokalisierten `comment`. Gleichnamige Datensätze werden nicht mehr über unterschiedliche Typen, Ganztags-/Halbtagsangaben oder Kommentare hinweg zusammengeführt.

- `Public` mit `FullDay` kann einen gesetzlichen ganzen Feiertag darstellen.
- `Bank`, `Optional` und `HalfDay` bleiben ausdrücklich qualifiziert; Angaben wie „from 12:00“ bleiben sichtbar.
- `BackToSchool` und `EndOfLessons` sind Schulkalenderinformationen. Nur `School` mit `FullDay` ist ein ganzer Ferientag.
- Eine tatsächliche Gebietsauswahl ist bei bekannten regionalen Datensätzen zusätzlich erforderlich. Italien und Spanien haben derzeit keine Regionsauswahl. Ihre lokalen beziehungsweise regionalen Termine bleiben mit Gebietscode sichtbar, erzeugen aber keine pauschalen ganztägigen Feiertags-/Ferienmarkierungen und keine entsprechenden Arbeitszeitprojektionen.
- Ein passender synchronisierter Termin erzeugt neben dem qualifizierten Anbieterbeleg keinen zusätzlichen unqualifizierten Ganztagfeiertag.

Monat, Woche, Jahresübersicht, Terminübersicht, Druckansichten, ODS und Arbeitszeitprojektion benutzen dieselbe Unterscheidung. Die Hauptzähler in den Einstellungen zählen echte ganze Feiertage/Ferienperioden; weitere Termine erscheinen als zusätzliche Informationen. Die fünf ergänzten UI-Schlüssel sind in allen 19 übersetzten Katalogpaaren und Windows-Webkatalogen enthalten; Englisch ist die Quellsprache.

### Leere oder teilweise Daten überschreiben keinen bestätigten Bestand

Eine leere HTTP-200-Antwort bedeutet nicht, dass ein Jahr keine Feiertage oder Ferien besitzt. Die vier Adapter geben dafür keine Löschautorität aus. Der gemeinsame Importer prüft in allen Ländern die tatsächlichen Jahre und Gebiete des laufenden Auftrags.

Ein Schulscope benötigt mindestens eine echte, gebietsbezogen verwendbare ganztägige `School`-Zeile und Nachweise an beiden Kalenderjahresrändern. Ein tatsächlich ganzer gesetzlicher Feiertag derselben Antwort und desselben Gebiets darf einen Rand abdecken, etwa Neujahr. Bank-, optionale und halbe Feiertage sowie Unterrichtsmarker genügen nicht. Dieses konservative Kriterium schützt den Cache; es beweist **keine amtliche Vollständigkeit**.

Falsche Namens-, Kommentar- oder Regionsformen brechen den Callback nicht ab. Vollständig ungültige Antworten bleiben ohne Mutation; gültige positive Zeilen einer gemischten Antwort können ergänzt werden, ohne für den betroffenen Bereich alte Daten zu löschen.

Gesetzliche Feiertage und Schulferien erhalten getrennte Hinweise auf unbestätigte Jahre. Der begrenzte, validierte letzte Status wird in `ort.abrufNachweis` gespeichert und bleibt nach dem regulären SaveACK und Wiederöffnen erhalten. Er gilt nur für das passende Buch und die passende Auswahl. Die Abwahl von Schulferien blendet ausschließlich den Schulhinweis aus. Dieser gespeicherte Status dient nur der Anzeige und erteilt niemals Löschautorität.

## 2. Konkrete Datenlücken und verbleibende Gebietsgrenzen

Die folgenden Aussagen beziehen sich auf die gebundenen Liveantworten vom 29.11.2026, nicht auf eine allgemeine Aussage, dass amtliche Kalender nicht existieren.

| Land/Gebiet | Beobachteter Anbieter-/Produktstand |
|---|---|
| Italien | Schulantwort 2027 leer; 2026 endet der gelieferte Bestand am 16. Juni. Regionale Schulkalender, derzeit keine Regionsauswahl im Produkt. |
| Spanien | Beide Antworten 2027 leer; Schulbestand 2026 endet am 23. Juli. Regionale/provinzbezogene Termine benötigen eine eigene Auswahl. |
| Liechtenstein | Schulantwort 2027 enthält nur die bereits 2026 beginnende Weihnachtsperiode bis 6. Januar. |
| Luxemburg | Schulbestand 2027 endet am 14. September. Bankfeiertage müssen von gesetzlichen ganzen Feiertagen unterschieden werden. |
| Belgien | Deutschsprachige Gemeinschaft ohne Schulzeile 2027; die anderen Gemeinschaften belegen deren Kalender nicht. |
| Frankreich | Verschiedene Übersee-/Korsika-Bestände bleiben unvollständig. Bestehende Gebietspatches und die neue RU/YT-Ergänzung sind getrennte Anbieteränderungen. |
| Schweiz | Kanton allein genügt nicht für jede Gemeinde oder Schulart; insbesondere Graubünden hat untergeordnete Gebiete ohne passende kommunale Produktauswahl. Daraus folgt kein erfundener Datumsfehler. |
| Polen | Bereits vorhandener Schulferienguard #864/#865 bleibt aktiv. Gesetzliche Feiertage bleiben davon getrennt. |
| Tschechien | Landesweite Daten bleiben nutzbar; noch keine Produktfreischaltung der zwei Prager Schulgruppen ohne gehosteten Nachweis. |

Der Anbieter führt 36 Länder, das Produkt bietet zwölf davon an. Die übrigen 24 werden im Bericht ausdrücklich als **noch nicht integriert** ausgewiesen. Aus einer übersetzten Oberfläche folgt keine Unterstützung aller Länder, in denen diese Sprache gesprochen wird.

## 3. Réunion und Mayotte

Der [Quellenbericht](provider-reunion-mayotte/README.md) enthält alle amtlichen URLs, Original-JSON-/ICS-Snapshots, Zeitstempel, Hashes, Datumsumrechnung und verbleibende Abnahmegrenzen.

| Gebiet | Korrektur der vollen Ferientage |
|---|---|
| Réunion, Oktober 2026 | 11.–25.10.2026 statt 11.–24.10.2026 |
| Réunion, Südwinter 2027 | 04.07.–16.08.2027 statt 11.07.–15.08.2027 |
| Mayotte, Februar/März 2026 | 01.–08.03.2026 statt 02.–08.03.2026 |
| Mayotte, Frühjahr 2026 | 01.–17.05.2026 statt 26.04.–11.05.2026 |
| Mayotte, Sommer 2026 | 05.07.–23.08.2026 als `School` statt 04.07.–21.08.2026 als mehrwöchiges `EndOfLessons` |

Hinzu kommen fünf fehlende Mayotte-Perioden für 2026/27. Bestehende IDs bleiben unverändert. Die neuen IDs sind festgelegt und gegen den gesamten Ferien-/Feiertagsbestand sowie gemeinsam mit den bereits übergebenen sechs Datenpatches auf Kollisionen geprüft.

Die Datumsregeln unterscheiden Unterrichtsschluss, ersten vollen Ferientag und morgendlichen Schulbeginn. Die Rückkehr der Lehrkräfte beendet nicht die Schülerferien. Für das Ende der Réunion-Ferien 2027 wird ausdrücklich die regionale Verordnung verwendet; das Ministeriums-ICS enthält dort nur einen Unterrichtsschlussmarker. Die eingeschränkte Abrufbarkeit des PDF ist im Quellenbericht offengelegt.

## 4. Prüfstand

Alle produktbezogenen Desktopprüfer laden die vollständigen tatsächlichen Linux- und Windows-Skripte. Die nativen Antworten werden für diese Regressionen kontrolliert geliefert. Sie ersetzen keine native WebView-/Geräteabnahme.

| Prüfung | Nachweis |
|---|---|
| Desktop-Cache und laufende Aufträge | 184 Fälle; `evidence/cache-final.json` |
| MCP und dauerhafter SaveACK | 32 Fälle; `evidence/mcp-final.log` |
| Zusatzvertrag: Regionsformen, Statuspersistenz, Auswahl/Buchbindung, Jahresrand und Zähler | 40 Fälle; `evidence/coverage-contract-final.json` |
| Bedeutung, Synchronisation, Gebiete, Kalenderansichten, Druck und ODS | 90/90 Fälle; Endbericht `evidence/semantics-final.json` |
| Python-Anbieter | 44 gezielte Holidaytests, darin 8 Sprach-/Semantiktests |
| Neue UI-Texte | 343/343 Prüfungen einschließlich 38 echten `msgfmt --check --check-format`-Kompilierungen |
| Réunion-/Mayotte-Datenpatch | 1794/1794 Quellenprüfungen, 1460 Tagesvergleiche, 20/20 JSON-/ICS-Abgleiche, 10/10 erkannte Negativmutationen |
| Gemeinsame Anbieterdatenpatches | 14.101 eindeutige Datensatz-UUIDs, keine Kollision; `provider-reunion-mayotte/combined-patch-check.json` |
| Anwendung auf aktuellen Produkt-main | Alle 77 betroffenen Dateien bytegleich zum geprüften Kandidaten; `evidence/current-main-apply.json` |
| Native C#-Compiler-/Hostprüfungen | 51/51 Bridge-/Parserfälle und 90/90 Schulgruppen-/Regionsfälle; SDK 8.0.428, Runtime 8.0.34; beide Builds ohne Warnungen/Fehler. |
| Kotlin-Compiler/JUnit-Servicehost | 34/34, keine Skips; ganze bytegleiche Produktdateien, Quellen nach dem Lauf unverändert. |
| Swift-Release-Compiler/XCTest auf macOS | 26 Fälle: 25 bestanden, 1 ausdrücklich deaktivierter Live-HTTP-Fall übersprungen, 0 Fehler. |

Der [tatsächliche Gesamtworkflow 46245249405](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46245249405) ist **erfolgreich**. Er prüfte den unveränderlichen Reviewcommit `9744c483070974ff43a0fb62160526ee23c89541` und Patch-SHA-256 `69048ab733c157e6a5034972d26579e874643da95531fbcff25d01c92db80dbc`. Alle drei angewandten Quellmanifeste stimmen für sämtliche 77 Dateien mit dem Kandidaten überein. Die drei Archive wurden tatsächlich heruntergeladen und gegen ihre SHA-256 geprüft; Logs, Quelldateibindungen und [kompakte Zusammenfassung](evidence/native-ci/summary.json) sind hier dauerhaft enthalten.

Swift wurde mit Xcode 16.4 / Swift 6.1.2 auf macOS 15.8.2 ARM64 ausgeführt. Die 26 tatsächlichen XCTest-Ergebnisse stehen im erhaltenen `swift-holidays.log`. Die zusätzlich erzeugte Swift-Testing-XML gehört zum getrennten neuen Testrunner mit null Fällen; sie wird nicht als XCTest-Zählung verwendet. Der einzige übersprungene Fall ist `testLivePublicHolidayServiceWhenRequested`.

Die ursprüngliche 24er-Semantikprobe bestand auf unverändertem `e7175d1` nur in 2/24 Fällen und mit den Korrekturen in 24/24. Die späteren zusätzlichen Repros erweitern diese Serie; die unterschiedlichen Seriengrößen werden nicht als identischer Vorher/Nachhervergleich ausgegeben.

### Gebundene Basis und Anwendung

Produktbasis: `e7175d169afd62c094214363602397866f769608`. Integrationsbasis des Reviewzweigs: `ce3c79ef78d9e4dd36f608ea2b692b0c7022d2f0`. Die zwei dazwischenliegenden Commits berühren keine der betroffenen Produktdateien. [Manifest](product-source-manifest.json) und Anwendungsnachweis binden den konkreten Patch und alle resultierenden Dateien.

Abschließend wurde auch der inzwischen weitergelaufene `main` `7c8267bd0ed2a3722dc13042b6ec7310baf432ae` geprüft. Die zwei weiteren Commits ändern ausschließlich macOS-Hostassertions und MCP-Dokumentation. Der vollständige Produktpatch ließ sich auch dort tatsächlich anwenden; sämtliche 77 resultierenden Patchdateien sind bytegleich zum erfolgreichen CI-Kandidaten. [Gebundener Nachweis](evidence/latest-main-compatibility.json). Der Quellpatch blieb unverändert; ein identischer nativer Prüflauf wurde nicht nochmals ausgelöst.

In einer sauberen Produktarbeitskopie:

```bash
git apply --check patches/codereview-holiday-country-language-2026-11-29/product-followup-860.patch
git apply patches/codereview-holiday-country-language-2026-11-29/product-followup-860.patch
```

Die 19 generierten, minifizierten Webkataloge sind als normale Git-Binärdeltas verpackt. Dadurch bleibt der vollständige Patch klein. Die lesbaren Übersetzungsänderungen stehen in denselben Hunks in den PO/POT-Dateien; die resultierenden Webdateien wurden gegen diese geprüft. `git apply` benötigt keinen besonderen Generator oder zusätzlichen Entpacker.

Die neue Prüfliste ist im vorhandenen `tests/run.js` ergänzt. Der separate Workflow führt nur die betroffenen Desktop-/Anbieterproben aus, protokolliert Patch- und Quelldateihashes und erzeugt keine installierbaren Pakete. Die Tabletprüfung kompiliert ganze, bytegleiche Produktdateien auf der JVM mit den Produktversionen; sie ist keine Android-Geräteprüfung. Der bestehende optionale Swift-Livetest bleibt bewusst als Skip erkennbar.

## 5. Präziser Rest für die Integration

1. Produktpatch mit den hier gebundenen Prüfungen in den aktuellen Produktstand übernehmen; inzwischen geänderte Dateien vorher vergleichen. Diese Übergabe selbst verändert `main` nicht.
2. Neuen RU/YT-Datenpatch mit dem regulären Anbieter-CLI-/PostgreSQL-Import und den gebietsgefilterten FR-RU-/FR-YT-Abfragen prüfen. Ungefiltertes FR, andere Gebiete und gesetzliche Feiertage müssen unverändert bleiben. Diese neue Anbieterimport-Abnahme ist noch nicht ausgeführt.
3. Erst nach Anbieterübernahme und Deployment die tatsächlichen gehosteten Antworten erneut gegen IDs, Daten, Typen und Gebiete prüfen. Noch offene lokale Gebietsauswahl und lückenhafte Jahre bleiben ausdrücklich unbestätigt.

### Aktualisierung zum bereits vorhandenen CZ-Nachweis

Der zuvor rote vollständige Anbieter-Rückvergleich wurde inzwischen durch den [erfolgreichen Lauf 46242312554](https://github.com/maik3531/openholidaysapi/actions/runs/46242312554) abgeschlossen: 13.931 Datensätze aus 36 Ländern, vollständiger Rückvergleich und lokale Prager Gruppenabfragen bestanden. Das frühere Schweizer Schreibweisenproblem ist erledigte Historie, kein neuer offener Auftrag. Die gehostete Gruppenliste war zum gebundenen Beobachtungszeitpunkt weiterhin leer. [Genaue Einordnung und unveränderliche Belege](provider-reunion-mayotte/CZ-IMPORT-OBSERVATION.md).

Datenattribution: OpenHolidays API Data unter ODbL 1.0; amtliche französische Datumsquellen unter den im jeweiligen Quellenbericht genannten Bedingungen. Die Prüfberichte enthalten keine persönlichen Kalenderdaten.
