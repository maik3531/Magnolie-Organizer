# Totensonntag: Grabstein mit Kreuz – #853

Nutzerauftrag vom 5. Dezember 2026: Bei Totensonntag soll ein Kreuz oder
Grabstein erscheinen. Der Folgepatch ergänzt einen abgerundeten Grabstein
mit mittigem Kreuz als eigenes, passives SVG-Wasserzeichen.

**[Einzelpatch herunterladen](https://github.com/maik3531/Magnolie-Organizer/commit/82351a5c86c1991128c79b77a36ac1647666a50e.patch)**
· [geprüfte Produktquelle](https://github.com/maik3531/Magnolie-Organizer/commit/82351a5c86c1991128c79b77a36ac1647666a50e)
· [Issue #853](https://github.com/maik3531/Magnolie-Organizer/issues/853)

![Originale Produktpfade in zwei Größen und als schematisches Wasserzeichen](vorschau.png)

## Verhalten und Gestaltung

- Motiv `memorial-gravestone`: drei eigene SVG-Pfade für Grabstein, Kreuz und
  Sockel. Das gefüllte Kreuz bleibt auch bei 40 Pixeln klar; Kontur und Sockel
  verwenden den vorhandenen Linienstil. Kein Text und keine externe Ressource
  im Produktmotiv.
- Kulturelle Zuordnung `de-totensonntag` bei ausdrücklich gewähltem Deutschland:
  Sonntag vor dem 1. Advent, also der Sonntag vom 20. bis 26. November.
- Die bestehende moderne Anzeigegrenze deutscher Kulturmotive ab 1991 wird
  verwendet. Sie bezeichnet keinen historischen Beginn des Totensonntags.
- Andere Länder, fehlende Landeswahl und eine deutsche Region bei fremdem Land
  erhalten daraus kein deutsches Motiv. Die bestehenden Kalenderdaten,
  Feiertagsanbieter und Adventskerzen behalten ihre Funktion.
- Linux und Windows enthalten dieselbe Motivquelle; macOS und Tablet beziehen
  sie über ihre vorhandenen Projektionswerkzeuge. Kein zusätzlicher UI-Schalter.

Die Datumsregel ist durch die [EKD](https://www.ekd.de/stille-zeit-51980.htm)
und [Berlin – Evangelisch](https://www.berlin-evangelisch.de/beten-und-feiern/kirchliche-festtage/ewigkeitssonntag)
belegt. Die [EKD-Mitteilung vom 19. November 2026](https://www.ekd.de/fehrs-zum-ewigkeitssonntag-2026-99462.htm)
bestätigt den 22. November 2026 ausdrücklich. Die übrigen Fixtures sind aus
dieser Regel berechnete feste Testdaten:

| Jahr | Totensonntag |
|---|---|
| 2022 | 20. November |
| 2025 | 23. November |
| 2026 | 22. November |
| 2027 | 21. November |
| 2028 | 26. November |
| 2029 | 25. November |
| 2030 | 24. November |

Damit sind alle sieben möglichen Novembertermine erfasst. Der 29. November
2026 wird ausdrücklich als 1. Advent mit einer Kerze geprüft.

## Quellstand und Übernahme

- Zweig: `patch/853-totensonntag-svg-20261205`.
- Produktcommit: `82351a5c86c1991128c79b77a36ac1647666a50e`.
- Identischer lokal geprüfter und entfernt gesicherter Produktbaum:
  `4302bfaa50f2142d36058db8c84a0d821ed0a64c`.
- Direkte öffentliche Basis: `2263ad4343b7dd30eb824fc06c46a4fc45748951`
  auf `patch/909-910-festive-svg-20261205`, einschließlich der bereits
  ausgewählten Weihnachts- und Faschingsmotive.
- Gelesenes öffentliches `main`: `f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7`.
  Gegenüber der ursprünglichen Patchbasis `466f7b4b388922b2c90a23ffb1ded6b11068a59a`
  enthält es nur die beiden späteren README-Änderungen. Sie werden durch diesen
  Einzelpatch nicht berührt.

Codex hat den Abgleich von #909/#910 inzwischen abgeschlossen und die
öffentlichen SVG-Varianten ausgewählt, laut
[#909](https://github.com/maik3531/Magnolie-Organizer/issues/909#issuecomment-7436761673)
und [#910](https://github.com/maik3531/Magnolie-Organizer/issues/910#issuecomment-7436761950).
Der dort genannte gemeinsame private Pin lautet
`d65c7bdf80c2564a6a468db9d8fd25582c11afcd` (`work/909-910-reviewed-public-svg`).
Dieser private Stand wurde hier nicht eingesehen. Laut den Rückmeldungen
weicht er nur in späteren README-Änderungen vom gewählten öffentlichen Stand ab.

Der oben verlinkte Einzelpatch enthält ausschließlich die Totensonntag-
Ergänzung mit passenden Tests und Vertrag. Für die gemeinsame Folgequelle
diesen Patch nach Prüfung mit `git apply --check` übernehmen; die bereits
ausgewählten Patches #909/#910 nicht erneut anwenden.

## Tatsächlich geprüft

| Prüfung | Ergebnis |
|---|---|
| `appearance-model.cjs` | Bestanden; 25 neue Datums-/Regionsfälle, SVG-Teile und bestehende Modellprüfungen |
| `appearance-ui.cjs` | 40 Durchläufe bestanden: zwei Desktopquellen × 20 Sprachen; erweiterte Datumsmatrix je Desktop im englischen Host |
| Kataloggenerator `--check` | Bestanden, 36 Länder / 3.028 Einträge / 10 erzeugte Dateien |
| Reguläre macOS-Projektion und Vergleich | Bestanden, 634 Eingaben / 1.313 Ausgaben |
| macOS-Webhost | 946 Assertions bestanden, einschließlich sieben neuer Totensonntagfälle |
| Reguläre Tablet-Projektion und `--check` | Bestanden, 573 Eingaben / 84 Ausgaben |
| Tablet-Webhost | 206 Prüfgruppen bestanden; sieben neue Totensonntagfälle innerhalb der bestehenden Kalendergruppe |
| Plattformparität | Alle vier `appearance.js` bytegleich |
| SVG-Rasterprobe | 40/80 Pixel mit Sharp/librsvg gerendert und visuell geprüft; keine abgeschnittenen Konturen |
| Porttests und eingebetteter nativer JS-Prüfer | JavaScript-Syntax bestanden; native Motivmatrix auf 44 Fälle ergänzt |
| `git diff --check` und unabhängiges Quellreview | Bestanden |

Der erste Desktop-UI-Aufruf endete vor dem Teststart wegen einer im frischen
Windows-Checkout fehlenden generierten `normative-timezones.js`. Nach Erzeugung
mit dem vorhandenen Zeitzonenwerkzeug bestanden alle 40 Läufe. Der frühere
Aufruf und der erfolgreiche Lauf stehen im [Prüfprotokoll](pruefprotokoll.txt).
Mac- und Tablet-Host bestanden jeweils im ersten Lauf.

SHA-256 der vier identischen Motivdateien:
`b50aeaac9573edb0b65d0f7297e7338dfb6b3e18f95f63f2152da78f9b298b1a`.
Tablet-Projektionshash:
`0a96b6d46c0de85cdf1ebc1a124a2291cd6246ae2242edd1ab15d6d49563d363`.

[Einzelnes Produkt-SVG](totensonntag.svg) · [Vektorvorschau](vorschau.svg)
· [Prüfprotokoll und Quellbindungen](pruefprotokoll.txt).
Die Kalenderzelle in der Vorschau ist schematisch; sie verwendet die originalen
Produktpfade und die vorhandene Deckkraft von 9 Prozent. Die Pixelgrenzen
liegen bei 40 Pixeln innerhalb von x=6–33 / y=3–36 und bei 80 Pixeln innerhalb
von x=13–66 / y=7–73.

## Grenze und nächster Schritt

Die Hostprüfungen laufen in jsdom/V8, die Rasterprobe in librsvg. Sie belegen
keine native WKWebView-/Android-Geometrie. Kotlin-Bau, native Geräteprüfung,
Folgepakete und Veröffentlichung wurden nicht durchgeführt. Der Patch ist
öffentlich für die gemeinsame Codex-Folgequelle gesichert; die native
Paketabnahme bleibt offen. Das übergeordnete Issue #853 wird durch diesen
Einzelpatch nicht vollständig abgeschlossen.
