# SVG-Patches für Weihnachten und Fasching – #909 / #910

**Stand: 5. Dezember 2026.** Die beiden Quellpatches sind für die Übernahme
vorbereitet und gemeinsam geprüft. Die nachfolgenden Nachweise betreffen
die Webquellen, die regulär erzeugten Portprojektionen und die SVGs.
Eine installierte Paketversion wurde in diesem Prüflauf nicht abgenommen.

## Übernahme

Basis ist `466f7b4b388922b2c90a23ffb1ded6b11068a59a` auf `main`.
Der Vergleich mit der ursprünglichen Prüfbasis `59f2f03152d91260acdf8c02010fafd71683064d`
enthielt ausschließlich Änderungen an den beiden READMEs.

Arbeitszweig: `patch/909-910-festive-svg-20261205`.

1. [Weihnachtspatch #909](https://github.com/maik3531/Magnolie-Organizer/commit/c9a4cd80de99a776a804ee547c13611db2e2dcf1)
   · [direkte Patchdatei](https://github.com/maik3531/Magnolie-Organizer/commit/c9a4cd80de99a776a804ee547c13611db2e2dcf1.patch)
2. [Faschingspatch #910](https://github.com/maik3531/Magnolie-Organizer/commit/42f4a8af3b42ab544e1a17a3e931ec07da80b61e)
   · [direkte Patchdatei](https://github.com/maik3531/Magnolie-Organizer/commit/42f4a8af3b42ab544e1a17a3e931ec07da80b61e.patch)

```bash
git fetch origin patch/909-910-festive-svg-20261205
git cherry-pick c9a4cd80de99a776a804ee547c13611db2e2dcf1
git cherry-pick 42f4a8af3b42ab544e1a17a3e931ec07da80b61e
```

Die in älteren Issue-Kommentaren genannten Zweige `work/909-christmas-watermarks`
und `work/910-carnival-watermarks` waren bei dieser Bearbeitung im öffentlichen
GitHub-Repository nicht abrufbar. Codex hat während der Bearbeitung klargestellt,
dass beide im autorisierten **privaten Projekt-Git** liegen und dort zurückgelesen wurden:

- #909: `e0c97d3cda140df2681fd9f0aaceede371f9cf50`
  ([Klarstellung im Issue](https://github.com/maik3531/Magnolie-Organizer/issues/909#issuecomment-7436521781)).
- #910: `10529ea496734e7fd8f82e20aa88adfa87ef0994`
  ([Klarstellung im Issue](https://github.com/maik3531/Magnolie-Organizer/issues/910#issuecomment-7436522044)).

Diese privaten Quellen wurden in diesem Prüflauf nicht eingesehen. Die hier
verlinkten öffentlichen Commits sind der angeforderte zweite Abrufstand für
Codex' angekündigten Abgleich. **Vor der Übernahme beide Varianten vergleichen
und nicht doppelt anwenden.** Die öffentlichen Patches wurden deshalb nicht
automatisch mit `main` zusammengeführt.

## Sichtbares Verhalten

| Auswahl / Datum | Ergebnis |
|---|---|
| Deutschland, 24.12.2026 | Weihnachtsmann |
| Deutschland, 25. und 26.12.2026 | Tannenbaum mit Stern, Schmuck und Stamm; kein Weihnachtsmann |
| Russland, 6. / 7.1.2026 | Weihnachtsmann / Tannenbaum nach den vorhandenen lokalen Regeln |
| Frankreich, 26.12.2026 | Kein aus Deutschland übernommener Tannenbaum |
| Keine Länderwahl, 24.12.2026 | Bestehender allgemeiner Weihnachtsmann |
| Deutschland, Rosenmontag | Luftschlangen und Konfetti |
| Deutschland, Faschingsdienstag | Eigene Harlekinmaske mit Gesichtskontur, Augen und Mund |
| Deutschland, Aschermittwoch | Luftschlangen und Konfetti |
| Ein Faschingstag fällt auf den 14. Februar | Beide Valentinsherzen zusammen mit dem jeweils passenden Tagesmotiv |

Die deutsche Faschingszuordnung verwendet Ostern minus 48, 47 und 46 Tage
und behält die bestehende Untergrenze 1991. Sie wird nicht auf andere Länder
oder abweichende regionale Termine übertragen. Die Tests berücksichtigen
auch eine fremde Landeswahl mit deutscher Regionskennung.

Für Weihnachten wird nur die gemeinsame Motivzuordnung der Identität
`christmas` auf `christmas-tree` geändert. **Alle 98 Datums-/Regionsregeln
und alle 72 Quellen bleiben unverändert.** Bei ausdrücklicher Länderwahl
greift für Heiligabend ausschließlich deren belegter Katalog; die frühere
allgemeine Rückfallregel greift nur noch ohne Länderwahl. Nikolaus und
Advent behalten ihre bestehende Darstellung. Feiertagsdatensätze,
Kalenderanbieter, Termine und Zeiterfassung werden durch die Motive nicht verändert.

Die maßgebliche Weihnachtszuordnung steht in
`contracts/holiday-festival-identities.json`. Die Generatorvalidierung und
die Quellenprüfsummen wurden zusammen aktualisiert; erneutes Generieren
erhält den neuen Baum. Linux und Windows enthalten dieselbe `appearance.js`.
macOS und Tablet übernehmen diese Datei durch ihre vorhandenen Projektoren.

## SVG-Vorschauen

Die Pfade stammen vollständig aus den jeweiligen Produkt-SVGs. Die Bilder
zeigen die Konturen mit 40 und 80 Pixeln sowie eine **schematische Kalenderzelle**
mit der bestehenden Deckkraft von 9 %. Es sind keine Screenshots installierter
Programme. Die Rasterkontrolle erfolgte mit sharp 0.35.5 / librsvg 2.63.2.
Bei allen sechs Einzel- und Kombimotiven berühren die gerenderten Pixel bei
40 und 80 Pixeln keinen Bildrand; Gesicht, Baum und beide Herzen sind erkennbar.

![Weihnachtsmotive: SVG-Probe in zwei Größen](weihnachten.svg)

![Faschingsmotive und Valentinskombinationen: SVG-Probe in zwei Größen](fasching.svg)

## Tatsächlich ausgeführte Prüfungen

| Prüfung | Ergebnis |
|---|---|
| `python3 tools/generate_holiday_catalog.py --check` | Bestanden; 10 generierte Dateien stimmen mit ihren Quellen überein |
| `node magnolie-organizer/pruefungen/appearance-model.cjs` | Bestanden |
| `node magnolie-organizer/pruefungen/appearance-ui.cjs` | **40/40** Läufe: alle 20 Sprachen in beiden Desktop-Weboberflächen |
| `node magnolie-organizer-windows/tests/holiday-cultural-motifs.js` | **110/110** Fälle bestanden |
| `node magnolie-organizer/pruefungen/test-nl-pakjesavond-853.cjs` | **63/63 je Desktop**, insgesamt 126 |
| Frische macOS-Projektion + `tests/ui_host.mjs` | **926 Assertions** bestanden |
| Frische Tablet-Projektion + `tools/project-web.cjs --check` | Bestanden |
| Vollständige Tablet-`tests/web.test.cjs`, serieller Wiederlauf | **206 Prüfungen** bestanden |
| Eingebettetes aktualisiertes Tablet-Wasserzeichen-JavaScript | Syntaxprüfung mit `vm.Script` bestanden |
| Linux, Windows, macOS-Projektion, Tablet-Projektion | `appearance.js` in allen vier Fällen bytegleich |
| `git diff --check` | Bestanden |

Die Datumsfälle enthalten unter anderem die deutschen Dreitagesfolgen
2025–2028 einschließlich **29. Februar 2028** und Valentinstagskollisionen
am Montag (14.2.1994), Mittwoch (14.2.2024) und Dienstag (14.2.2040).
Die Weihnachtsprüfung umfasst belegte Dezember-/Januartermine, Länder und
Regionen, Grenzen der hinterlegten Jahresbereiche, unveränderte Kalender-
und Arbeitszeitdaten sowie Speichern und Wiederöffnen im Testhost.

Der erste kombinierte Tablet-Gesamtlauf hatte die vollständige Motivmatrix
bestanden, brach später aber im unveränderten Gesundheitsformular-Prüfer
`port-adapters/tests/domains-host.cjs:75` ab: Der erwartete Vitalwerte-Knopf
wurde vor `.click()` nicht gefunden. Derselbe unveränderte Helfer bestand
anschließend isoliert mit 23 Prüfungen. Der einmalige serielle Gesamtlauf
bestand anschließend vollständig mit 206 Prüfungen. **Die Ursache des ersten
Abbruchs ist unbestätigt; dafür wurde kein Produktfix vorgenommen.**
Die Ausgaben beider Versuche stehen im [Prüfprotokoll](pruefprotokoll.txt).

Zwei vorhandene Testaltlasten wurden eng an die tatsächliche Oberfläche
angepasst: Der Mac-Prüfer nutzt den vorhandenen Länderwähler statt eines
entfernten Bestätigungsknopfs; das Pakjesavond-Testdouble unterstützt den
bereits im Produkt verwendeten CSS-Klassenselektor für das Entfernen alter
Wasserzeichen. Die allgemeine Nikolaus-Erwartung ohne Länderwahl ist in
Mac- und nativer Tablet-Prüfung auf das bereits bestehende Stiefelmotiv berichtigt.

### Quellidentität

Der vollständig geprüfte kombinierte Produktbaum ist
`90ecdcd48261be07f6cb0843039dda6eb456ca0a`. Der GitHub-Produktbaum entspricht
exakt dem lokalen Prüfstand; lediglich die Commitmetadaten unterscheiden sich
durch die Übertragung über die GitHub-Verbindung.

```text
appearance.js (alle vier Plattformquellen): 64082 Bytes
SHA-256: 3bd53226cb660641cadbd9f9ae532bbdf1dd822008ee7866c1c35eaa01bacf2f

Tablet-Projektionsquelle:
67768dccfb0bd2523d64ce90b54e5dcc15e01cffb85165cba5ac236e3c534453
```

Der Mac-Lauf erfolgte vor der abschließenden Angleichung einer nativen
Tablet-Prüferwartung und der Übernahme der beiden README-Änderungen.
Mac-Eingaben und Mac-Testdatei blieben dabei unverändert. Die finale Tablet-
Projektion enthielt nach dieser Angleichung dieselben 64 Webausgabedateien.

## Grenze und nächster Schritt

Die Quellpatches sind zur Prüfung und Übernahme bereit. **Native Paketabnahme
ausstehend:** kein Windows-WebView2-, macOS-WKWebView-, Android-Emulator-/
Gerätelauf und keine installierte Linux-Paketabnahme in dieser Umgebung.
Die ergänzte Android-Instrumentierung wurde nicht mit Kotlin gebaut.

Nach Übernahme die üblichen Pakete bauen und die oben genannten deutschen
Weihnachts-/Faschingstage in der tatsächlichen Wochenansicht kontrollieren.
Dabei auch Russland im Januar, Frankreich am 26. Dezember und eine
Valentinstagsüberschneidung prüfen. Diese Quellsicherung ist keine
Paketveröffentlichung; die Issues behalten ihre offenen Abnahmepunkte.
