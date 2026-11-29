# #853 – zwölf Nationalmotive: Mac- und Tablet-Prüfung

Prüfdatum: 29. November 2026. Ausgangscommit:
e7175d169afd62c094214363602397866f769608.

## Ergebnis

Alle zwölf Nationalmotive bestehen die ergänzte Matrix in den tatsächlich
erzeugten Mac- und Tablet-Kalenderoberflächen unter JSDOM/V8. Es wurde kein
neuer Fehler der Produkt-Motivlogik festgestellt. Der Folgepatch behebt eine
nachgewiesene Lücke der Testabdeckung.

**Hostprüfung bestanden. Native Ausführung der neuen Fälle offen.**
Die neue Swift-Testdatei und die ergänzte Kotlin-Instrumentierung wurden hier
nicht kompiliert. Ihre JavaScript-Testlogik wurde ausgeführt bzw. auf Syntax
geprüft; dies ist kein WKWebView- oder Android-Nachweis.

Die im Issue bereits dokumentierten Codex-Übernahmen sind berücksichtigt.
Bestehende Motive werden nicht neu implementiert. Dieser Reviewzweig ist ein
Patchvorschlag für die spätere Codex-Übernahme; er ändert weder Produkt-main
noch installierte Geräte oder veröffentlichte Pakete.

## Konkrete bisherige Lücke

- Der aktuelle Mac-Hosttest enthielt positive Fälle für alle zwölf Länder,
  aber keine vollständige gemeinsame historische und negative Nationalmatrix.
- Der Tablet-Webtest enthielt ausdrücklich vier Nationalmotive (CH, NL, CZ,
  PL). Die native Kalenderprobe enthielt von den zwölf Nationalmotiven nur
  PL. Die bisherigen Zahlen 195 Webprüfungen und 36 native Kalenderfälle
  belegten daher keine vollständige Zwölf-Länder-Abdeckung.
- Der vorhandene allgemeine Mac-WKWebView-Test prüfte Titel, Sicherheitsseite
  und Schriften, aber keine Nationalmotive.

## Übernehmbare Patches

| Datei | Inhalt und Prüfstatus |
| --- | --- |
| national-motifs-host-853.patch | Mac-Hosttest, gemeinsam nutzbare JS-Fixture und Tablet-Webtest; ausgeführt und bestanden |
| national-motifs-native-853-after-host.patch | Neuer Mac-WKWebView-Test und ergänzte Android-Instrumentierung; **nach dem Hostpatch**, Quellreview/JS-Syntax geprüft, native Kompilation und Ausführung offen |

Beide Patches sind gegen den oben genannten Ausgangscommit geprüft. Der zweite
verwendet die gemeinsame Mac-Fixture aus dem ersten. Vor Übernahme aktuellen
main und die jüngsten Kommentare in #853 abgleichen. Nicht nochmals anwenden,
wenn Codex diese Änderungen inzwischen übernommen hat.

~~~sh
git apply --check patches/codereview-853-mac-tablet-2026-11-29/national-motifs-host-853.patch
git apply patches/codereview-853-mac-tablet-2026-11-29/national-motifs-host-853.patch
git apply --check patches/codereview-853-mac-tablet-2026-11-29/national-motifs-native-853-after-host.patch
git apply patches/codereview-853-mac-tablet-2026-11-29/national-motifs-native-853-after-host.patch
~~~

Diese Befehle sind für einen Checkout der Ausgangsbasis gedacht. Im
Reviewzweig selbst stehen die Teständerungen bereits in den Quelldateien.

## Umfang der neuen Matrix

Je Plattform **102 Nationalfälle**: zwölf Länder mit je fünf Fällen
(Festtag, Vortag, Folgetag, anderes ausgewähltes Land, fehlende Landeswahl)
plus 42 feste historische Fälle.

| Kalenderland | Nationalmotiv | Beispiel im neuen Test |
| --- | --- | --- |
| Deutschland | Brandenburger Tor | 03.10.2027 |
| Österreich | Parlament/Neutralität | 26.10.2027 |
| Schweiz | Laterne | 01.08.2027 |
| Frankreich | Kokarde | 14.07.2027 |
| Niederlande | Krone | 26.04.2025, vorgezogener Samstag |
| Belgien | Festbanner | 21.07.2027 |
| Luxemburg | Konzert/Feuerwerk | 23.06.2027 |
| Italien | Wahlurne | 02.06.2027 |
| Polen | Festbanner | 11.11.2027 |
| Liechtenstein | Höhenfeuer/Feuerkrone | 15.08.2027 |
| Tschechien | Proklamation/Flagge | 28.10.2027 |
| Spanien | Festbanner | 12.10.2027 |

Die Erwartungen beruhen auf den bereits quellenbelegten Regeln in
[contracts/appearance-v1.md](../../contracts/appearance-v1.md), nicht auf
Rückgabewerten des getesteten Motivmodells. Historische Fälle prüfen insbesondere
Italien 1947/48, den ersten Junisonntag 1977–2000 mit der Ausnahme 1986,
die Rückkehr zum 2. Juni 2001, niederländische Sonntagsverlegung sowie
Polen 1937/38, die Unterbrechung und den Wiederbeginn 1989. Die übrigen
Anzeigegrenzen haben jeweils einen positiven und negativen Grenzfall.

Alle Länder verwenden eine tatsächlich geladene deutsche Oberfläche.
Landeswechsel dürfen deren Sprache nicht ändern. Feiertagsdaten und beim
Mac zusätzlich die gespeicherte Notiz bleiben unverändert. Die bestehende
Adresse-allein-Gegenprobe und die bewusste Kalenderlandbestätigung aus #872
bleiben Teil der ausgeführten bestehenden Hosttests.

Die neuen Tests prüfen nichtleere SVG-Pfade, dekoratives aria-hidden und
fehlende Fokussierbarkeit. Der vorbereitete Mac-Geometriezweig öffnet den
Buchdeckel; die neuen nativen Tablet-Fälle schließen das Einstellungsfenster,
scrollen zur Zelle und kontrollieren deren Erreichbarkeit mit
elementFromPoint. Dadurch wird die neue Tablet-Nationalmatrix nicht hinter
einem Dialog vermessen. Die älteren Kultur-/Adventsproben sind unverändert.

## Ausgeführt

| Prüfung | Tatsächliches Ergebnis |
| --- | --- |
| Erweiterter Mac-Hostlauf | **825 Prüfaussagen bestanden**, darin 102 Nationalfälle für zwölf Länder |
| Vollständiger Tablet-Weblauf | **196 Prüfgruppen bestanden**, darin eine Gruppe mit 102 zusätzlichen Nationalfällen |
| Mac-Projektion unabhängig wiederholt | 579 Eingaben und 1.312 Ausgaben identisch |
| Tablet-Generator und erneutes --check | Bestanden vor und nach dem Weblauf |
| Gemeinsame Motivquelle | Linux, Windows, Mac-Projektion und Tablet-Projektion bytegleich |
| Tablet-Host-/Native-Vektoren | 12 aktuelle und 42 historische Vektoren identisch |
| JavaScript in Android-Instrumentierung | Alle drei Programme des Kalender-Motivszenarios erfolgreich geparst |
| Patchanwendung | Beide Einzelpatches nacheinander auf sauberem Basisindex geprüft; resultierende fünf Dateien bytegleich |
| Unabhängiger Quellreview | Testfälle, Projektionspfade, Ressourcen, Deckel/Modal und native Fensterlebensdauer geprüft |

Die Zähler sind unterschiedlich: Mac zählt Prüfaussagen, Tablet zählt
Prüfgruppen. 825 und 196 sind keine Anzahl nativer Gerätetests und werden
nicht zu einer vermeintlichen gemeinsamen Testzahl addiert.

### Gegenprobe auf die neue Testwirkung

Nur in einer Wegwerfprojektion wurde die bereits richtig implementierte
italienische Ausnahme für 1986 entfernt:

- Die alte Mac-Hostprobe bestand weiterhin mit 271 Prüfaussagen.
- Die neue Matrix scheiterte erwartungsgemäß bei IT 1986-06-01.
- Originalquelle und reguläre Projektion blieben unverändert.

Damit ist die zusätzlich gefundene Prüflücke reproduziert. Sie ist kein
Produktfehler auf der aktuellen Basis.

## Reproduktion

Vorhandene Projektgeneratoren und deren Voraussetzungen verwenden:
Node mit JSDOM 26.1.0, Python und GNU gettext. Die Linux-/Windows-Webkataloge
mit den vorhandenen werkzeuge/po_zu_js.py aus po/LINGUAS erzeugen, außerdem
Windows werkzeuge/po_zu_native.py. Die bestehende Mac-Abhängigkeitsvorbereitung
ist tools/project_import_helper.py --prepare-dependencies.

Für eine temporäre Mac-Hostprojektion den vorhandenen Einstieg
project_ui.inputs() und project_ui.project(snapshot, output) verwenden;
keine Produktdateien oder dauerhafte SourceFreeze-Datei ersetzen.
Anschließend:

~~~sh
MACOS_BETA_JSDOM=/absolute/path/to/jsdom/lib/api.js \
  node Magnolie-Organizer-macOS-Beta/tests/ui_host.mjs /absolute/path/to/temporary/Generated

node Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs
node Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs --check
NODE_PATH=/absolute/path/to/node_modules \
  node Magnolie-Organizer-Android-Tablet-Beta/tests/web.test.cjs
node Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs --check
~~~

Die Kataloggenerierung verändert auf dieser Basis fünf getrackte
Windows-Ausgaben (Native-Katalog und es/fr/hsb/it-Webkataloge). Diese
reproduzierbare Testvorbereitung ist in den Projektionshashes enthalten,
aber bewusst nicht Bestandteil der beiden Testpatches.

## Native Fortsetzung und Grenzen

- Auf einem passenden Mac die aktuelle Projektion erzeugen und den neuen
  NationalWatermarkWebKitTests mit gesetztem MACOS_BETA_UI_PATH ausführen.
  Der Test verwendet dieselbe bereits ausgeführte JS-Matrix und ergänzt
  native Geometrie. **Swift-Kompilation, WKWebView-Ausführung und installierte
  App-Abnahme sind hier nicht erfolgt.**
- Auf dem vorhandenen isolierten Android-Prüfweg die Debug- und Test-APKs
  neu bauen und die bestehende Suite calendar-watermarks starten. Sie
  muss nun zusätzlich nationalCases mit 102 Fällen nachweisen. Die
  bisherigen 29 Kultur-/Grenz- und sieben Adventsfälle bleiben getrennt.
  **Keine neue Kotlin-Kompilation, Android-Ausführung oder physische
  Tablet-Abnahme in diesem Review.**
- Die zusätzliche Chromium-Rasterprobe konnte in dieser Umgebung nicht
  starten: der Prozess scheiterte am erforderlichen lokalen Socket mit
  Operation not permitted. Deshalb **kein neuer Raster-, PDF- oder
  Drucknachweis**. Die gemeinsame Print-CSS-Regel ist statisch geprüft;
  frühere Druckbelege im Issue bleiben auf ihren damaligen Umfang begrenzt.

Die Grenzen der vorhandenen nativen Codex-Belege werden nicht auf die neuen
Fälle ausgedehnt. #853 bleibt für die weiterhin offenen Teile offen.
Kein neues Issue und keine Paketfreigabe.

## Belege

[results.json](results.json) enthält Quell- und Dateihashes, Testzähler,
Projektionsbindung und Gegenprobe. Die unveränderten Hostausgaben stehen in
[mac-host.log](mac-host.log) und [tablet-web.log](tablet-web.log).
