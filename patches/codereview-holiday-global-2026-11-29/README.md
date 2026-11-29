# Länder- und Regionalfolgepatch für #860

Dieser Reviewzweig enthält einen anwendbaren **Folgepatch auf Produkt-main
`8b319a8fa90a59f3124554b5275a3b340b1cdc62`**, Quellenbelege und einen isolierten
Vier-Plattform-Prüflauf. Die vorherige Ländererweiterung ist in dieser Basis
bereits enthalten. Der Produktpatch wird nur in den temporären CI-Arbeitskopien
angewandt; dieser Zweig führt keine Produktänderung nach `main` zusammen und
veröffentlicht kein installierbares Paket. Zuständige Aufgabe bleibt
[Issue #860](https://github.com/maik3531/Magnolie-Organizer/issues/860).

Diese Fassung ersetzt die früheren Reviewpatches mit SHA-256
`1a5188250a8eebc91815b3be763d3a98767f8789711c4f3dee750e81f1fd7de2` und
`8fe7a7ca6e97d04527497ab473057d6db566580864169d962e384cea0eeeb6da`.
Alle Fassungen verwenden dieselbe Produktbasis; nur die aktuelle Fassung anwenden.

## Geprüfte Übergabe

Der [abschließende Vier-Job-Lauf `46312169927`](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46312169927) auf
`757dcd449c510b401487cbfe37ae84b3cca330ae` ist erfolgreich. Alle 127 Produktdateien
stimmen in allen vier Jobs mit dem Manifest überein; der vollständige
Handbuch-Webtest und neun Katalogtests sind eingeschlossen. Der
[Prüfbericht](proof/VERIFICATION.md) enthält die vollständigen Ergebnisse,
behobenen Prüfhürden und verbleibenden Abnahmegrenzen.

## Umfang und konkretes Verhalten

Die Länderwahl wächst von **39 auf 71 Länder**. Zu den 35 bestehenden
OpenHolidays-Ländern kommen insgesamt **36 amtlich belegte Kalenderprofile**.
Der kanonische Katalog enthält **1.307 datierte Einträge** und **91 explizite
regionale oder fachliche Auswahlbereiche**. Ein Eintrag kann eine mehrtägige
Periode sein. Diese Zahlen bedeuten keine vollständige Abdeckung aller Schulen,
Kommunen und Beschäftigtengruppen.

Neu sind Kanada, Australien, Neuseeland, Dänemark, Norwegen, Indien, China,
Japan, Ukraine sowie 23 einzeln recherchierte arabischsprachige Länderprofile:
AE, BH, DJ, DZ, EG, IQ, JO, KM, KW, LB, LY, MA, MR, OM, PS, QA, SA, SD, SO,
SY, TD, TN und YE. Tschad wird zusätzlich zu den 22 Mitgliedern der Arabischen
Liga geführt und bleibt ausdrücklich informativ.

| Bereich | Umsetzung und verbleibende Grenze |
|---|---|
| Kanada | Provinzen und Territorien, eigener arbeitsrechtlicher Bundesbereich und getrennte Karfreitag-/Ostermontag-Varianten für Québec. Regionale Listen werden nicht zu einem nationalen Arbeitskalender vereinigt. Schulferien sind nur für belegte Bereiche enthalten. |
| Australien | Acht Staaten/Territorien sowie lokale Show-/Cup-Termine, regionale Ersatztermine und unterschiedliche Schulbereiche. Abendfeiertage werden mit Beginn um 18 bzw. 19 Uhr als Teilfeiertage erhalten. Unveröffentlichte Termine werden nicht berechnet. |
| Neuseeland | Originaldaten, veröffentlichte Montag-bis-Freitag-Ersatztermine und historische Jubiläumsgebiete bleiben alternative Bereiche. Die Gebiete werden nicht mit heutigen Verwaltungsgrenzen gleichgesetzt. |
| Dänemark/Norwegen | Nationale gesetzliche Feiertage und gesonderte Schulkalender für Vejle bzw. zwei Oslo-Schularten. Eine Schulbereichswahl beansprucht keine vollständige regionale Feiertagsliste. |
| Indien | Belegte Termine für Zentralregierungsstellen in Delhi/New Delhi einschließlich Änderungen 2026. Kein pauschaler Kalender für alle indischen Staaten oder Arbeitgeber; vorläufige religiöse Termine 2027 werden nur als Information geführt. |
| China | Veröffentlichte nationale Ruheperioden; elf verschobene Arbeitstage bleiben getrennte Hinweise. Regionale Zusatzfeiertage werden beim nationalen Abruf erhalten. |
| Japan | Veröffentlichte nationale Termine 2026/27 einschließlich Ersatz- und eingeschobener Feiertage. Keine extrapolierte Freigabe für 2028. |
| Ukraine | Benannte Kalendertage bleiben wegen des zeitlich begrenzten Rechtsstatus informativ. Keine automatische Arbeitsbefreiung oder vollständige Jahresersetzung. |
| Arabischsprachige Länder | Je Staat eigene Quellen und bestätigte Termine. Unter anderem VAE-Bund/Privatsektor sowie Irak-Bund/Kurdistan/Gemeinschaften getrennt. Keine gemeinsame arabische Liste und keine vollständige Jahresfreigabe. |

Die vorhandenen US-, GB-, RU- und TR-Profile bleiben mit ihrem dokumentierten
Geltungsbereich erhalten. Insbesondere bezeichnet `US-FED` den Bundesbereich,
nicht fünfzig geprüfte US-Staatskalender. Die bestehende polnische Ferien-Sperre
und die getrennten Anbieterarbeiten werden nicht aufgehoben.

## Behobene Regionalfehler

Eine nationale, vollständige Feiertagsantwort konnte zuvor gespeicherte
regionale Zusatzfeiertage löschen. Das Integrationsreview reproduzierte dies
mit einer aus dem eingebetteten CN-Katalog erzeugten Produktantwort und
einem zuvor vorhandenen `CN-XJ`-Eintrag in
beiden Desktopeditionen. Nationale Ersetzungsbefugnis gilt jetzt ausschließlich
für nationale Zeilen. Regionale Zeilen benötigen ihren eigenen bestätigten
Geltungsbereich.

Die zuerst vorbereiteten DK-/NO-Schulbereiche enthielten ebenfalls eine zu
weite Public-Ersetzungsbefugnis. Diese wurde entfernt: `DK-VEJLE`, `NO-OSLO-GR`
und `NO-OSLO-VGS` importieren die positiven nationalen Feiertage, können aber
keine regionalen Ergänzungen löschen. Die unabhängigen Gegenproben prüfen alle
drei Bereiche gesondert. Speichern und Wiederöffnen gehören zur Regression.

Die Swift-/Kotlin-Gruppierung berücksichtigt im amtlichen Pfad zusätzlich
`nationwide`, damit ansonsten gleiche nationale und regionale Zeilen nicht
abhängig von ihrer Reihenfolge zusammenfallen. Im aktuellen Katalog gab es
keine solche Kollision; die Änderung schließt die unterschiedliche Behandlung
gegenüber Python und C#.

## Verfügbare Daten sind keine Vollständigkeitsbehauptung

Schema 2 trennt verfügbare Jahrgänge (`publicYears`, `schoolYears`) von explizit
bestätigter Ersetzungsbefugnis (`publicCoverage`, `schoolCoverage`). Nur der
genau passende Bereich und Jahrgang dürfen alte Einträge ersetzen. Alle 36
amtlichen Profile besitzen in diesem Stand **keine vollständige
Schuljahresfreigabe**. Teilkalender liefern belegte positive Termine und
erhalten sonstige Bestandsdaten.

Die vier nativen Adapter und beide Webkonsumenten prüfen diese Grenzen. Die
gemeinsame generierte Länderregistrierung speist außerdem beide nativen
Einrichtungsdialoge und die Anzeige in allen 20 Oberflächensprachen. Alternative
Gebiets-, Arbeitgeber-, Schul- und Ersatzterminmodelle lassen sich nicht über
„Alle Regionen“ oder einen manipulierten MCP-Auftrag vereinigen.

`PartDay` ist von `HalfDay` getrennt. Uhrzeit und örtlicher Bereich bleiben
in Anzeige, Cache, HTML-/ODS-Ausgabe und nach Wiederöffnung erhalten.
`Observance`, Banktage und Schulbeginn-/Schulende-Marker lösen keinen vollen
Feiertagsabzug aus.

## Festtage und Wasserzeichen

Der Nutzer hat ausdrücklich klargestellt: Ausnahmen für die dekorative
Darstellung betreffen im jeweiligen Land gebräuchliche Feste und Bräuche,
beispielsweise Heiligabend oder die vier Adventssonntage. Sie verleihen keine
Arbeitsbefreiung. Vorläufige Feiertagstermine, Bankschließtage oder Hinweise aus
Schul-/Behördenkalendern werden nicht allein durch ihren Datenstatus zu solchen
Festmotiven.

Dasselbe belegte Fest verwendet dasselbe vorhandene Motiv, unabhängig von
Sprache, Bezeichnung und Kalenderdatum. Die neue getrennte Festregistrierung
enthält 98 ausdrückliche Regeln für 52 Länder und die jeweils benannten
Geltungsbereiche. `christmas` und `christmas-eve` bleiben unterschiedliche
Festidentitäten, verwenden aber dasselbe vorhandene Weihnachtsmotiv.

Beispiele sind russisches Weihnachten am 7. Januar, armenisches Weihnachten im
Libanon am 6. Januar und die belegten Dezembertermine in Japan, Indien oder den
nordischen Ländern. Japan erhält dadurch keinen gesetzlichen Feiertag. Ein
Ersatzruhetag verschiebt das Festmotiv nicht: Der britische Weihnachtsersatz am
27. Dezember 2027 ist kein zusätzliches Weihnachtsfest. Die bestehende
Adventsregel wird nicht pauschal auf jedes Weihnachtsland übertragen.

Die Regeln sind unabhängig von Namen und Providerdaten und gelten nur im
geprüften Zeit-/Gebietsbereich. Unbelegte Gemeinschaftszuordnungen werden nicht
aus Sprache oder Herkunft erfunden. Die neuen Prüfungen kontrollieren dieselbe
Motividentität auf unterschiedlichen Terminen, die richtige regionale Auswahl
und unveränderte Arbeitszeitdaten einschließlich Speichern und Wiederöffnung.

## Prüfung und Anwendung

`product-source-manifest.json` bindet den Patch und jede daraus resultierende
Produktdatei per SHA-256. Jeder CI-Job wendet denselben Patch an und vergleicht
alle resultierenden Bytes vor seinen Tests. Der endgültige CI- und Quellenstand
wird in `proof/VERIFICATION.md` festgehalten.

```sh
git apply --check patches/codereview-holiday-global-2026-11-29/product-global-expansion-860.patch
git apply patches/codereview-holiday-global-2026-11-29/product-global-expansion-860.patch
python3 tools/generate_holiday_catalog.py --check
```

Bei einer neueren Produktbasis zuerst die Änderungen in `main` und die aktuellen
„In Bearbeitung durch Codex“-Hinweise in #860 prüfen. Insbesondere die bereits
übernommenen GOV.UK-/OpenHolidays-Attributionen und Paketkopierpfade erhalten.

Der Workflow `.github/workflows/holiday-global-860.yml` verwendet die bestehenden
Python-/C#-/Swift-/Kotlin-Prüfpfade und die vollständigen Desktop-Webskripte.
Compiler- und Serviceprüfungen ersetzen keine installierte GUI-, Geräte- oder
Paketabnahme. Der optionale Swift-Live-HTTP-Test bleibt ausdrücklich separat.

## Ergänzungen bei der Chatfortsetzung

Der erste native Lauf ist mit seinen tatsächlichen Ergebnissen in
[`proof/ci/46307414596`](proof/ci/46307414596/ci-summary-46307414596.json)
archiviert. Der Windows-Setup-Prüfhost berücksichtigt jetzt die inzwischen
benötigten Originalmethoden `ZoneId` und `SystemZone`: Roslyn extrahiert die
exakten Methoden aus `TimeZoneManagement.cs`, prüft ihre Grenzen und bindet
Originaldatei, Methoden und kompilierten Quellauszug mit SHA-256. Die
Zeitzonen-Produktimplementierung bleibt unverändert.

Die Handbuchkorrektur erläutert die eingebetteten amtlichen Kalender und die
weiterhin netzgestützten OpenHolidays-Bereiche, die ausdrückliche Gebiets- bzw.
Schul-/Arbeitgeberwahl, unvollständige Jahrgänge und die davon getrennten
Festidentitäten. Die englische Quelle, 19 Übersetzungskataloge und
Extraktionsvorlagen werden gemeinsam übergeben. Die regulär erzeugten
Web-/gettext-Kataloge werden aus diesen Quellen geprüft.

Die vollständige lokale Handbuchprüfung bestand nach Ergänzung der benötigten
SVG-Bauabhängigkeit `lxml`: neun Katalogtests sowie alle bestehenden Webprüfungen
in 20 Sprachen und beiden Plattformvarianten. Der Produktpatch erklärt
`python3-lxml` nun auch ausdrücklich als Debian-Bauabhängigkeit. Der Generator
und seine kanonischen QR-Ausgaben bleiben unverändert. Die Ursache und
Gegenprobe sind im [Prüfbericht](proof/VERIFICATION.md) gebunden.

## Quellen und öffentliche Nachweise

Die vier Kalender-Unterverzeichnisse `sources/canada-oceania`, `sources/asia-ukraine`,
`sources/nordic` und `sources/arabic` enthalten eigene normalisierte Fakten,
Builder/Prüfer, Quellen-URLs, Hashes und konkrete Attributionshinweise. Vollständige
fremde Webseiten/PDFs werden nicht pauschal weiterveröffentlicht. Die lokalen
Vollberichte dokumentieren die tatsächlich geprüften Quellenbytes. Öffentliche
Faktenprüfungen ohne Originaldateien melden diese fehlende erneute Quellenprüfung
ausdrücklich und geben sie nicht als bestanden aus.

Das zusätzliche Verzeichnis `sources/cultural-festivals` enthält die getrennten
Festidentitäten und ihre Belege. Ausschließlich die 35 ausdrücklich unter ODbL
veröffentlichten OpenHolidays-JSON-Antworten sind dort als Originaldaten enthalten;
fremde Kultur-/Kirchen-/Tourismusseiten werden nicht mitveröffentlicht.

Die Produkt-Lizenzhinweise werden in den vorhandenen Windows-Web- und
Debian-Copyright-Dateien ergänzt. Mac und Tablet übernehmen weiterhin die
kanonischen Hinweisbytes über ihre bestehenden Bauprojektionen.
