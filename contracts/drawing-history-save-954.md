# Zeichenblatt #954: Speichern und Wiederöffnen nach Undo/Redo

Stand: 09.12.2026. Geprüfte Basis: `63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e`
(`main`). Arbeitszweig: `work/954-drawing-save-tests`.
Der geprüfte Arbeitszweig ist nach Nutzerfreigabe in
[Entwurfs-PR #965](https://github.com/maik3531/Magnolie-Organizer/pull/965)
gesichert. Der erste veröffentlichte Commit `007be03f` enthält exakt den
Git-Baum des geprüften lokalen Commits `038560ed`:
`241ee6c8cc0419a11a88d165241b61f2c3880709`. Die anschließende Änderung
aktualisiert ausschließlich den Veröffentlichungsstand in den Übergabeunterlagen.

## Anlass und Änderung

[Issue #954](https://github.com/maik3531/Magnolie-Organizer/issues/954)
beschreibt einen Modellfehler: Eine Blattdrehung und deren Undo stellen
geklonte Striche wieder her. Das anschließende Stroke-Undo konnte den letzten
Strich wegen der alten Objektidentität nicht entfernen; Redo duplizierte ihn.
Der bisherige Patch prüfte History im Speicher, aber noch keinen vollständigen
JavaScript-Speicherauftrag mit anschließendem Neustart der Anwendung.

Der [vorhandene Undo-Patch](https://github.com/maik3531/Magnolie-Organizer/blob/c97fce592a081a51016c481a7004384a9fd152f8/patches/open-issue-review-2026-12-05/954-drawing-history.patch)
wurde unverändert auf die beiden kanonischen Zeichenmodule und den
Projektionshash angewendet. Seine SHA-256 lautet
`99a6648ebeaed2917889a73420a60c1f0aee71c160d985c04fe1e07f9f9cddbe`.
Beide korrigierten Zeichenmodule sind bytegleich; SHA-256:
`8a4792d1ac654a6f1c80a3f5722eacd778c67d36dbfe8c53049d81c1aaba8891`.
Weitere Produktlogik oder Dateiformate wurden nicht geändert.

Neu ist [drawing-history-save.js](../magnolie-organizer-windows/tests/drawing-history-save.js).
Die Datei nutzt die vorhandene Desktop-Prüfumgebung und die vollständige
Anwendung einschließlich `speichereJetzt`, Speicherwarteschlange,
`App.gespeichert`, Normalisierung und neuer `App.init`-Instanz. Sie ist im
regulären [Windows-Webtest-Runner](../magnolie-organizer-windows/tests/run.js)
registriert. Dessen bestehende Quellwahl prüft im Repository Windows und Linux
und berücksichtigt auch das eingebettete Linux-Layout des Windows-Quellarchivs.

Der bisherige [History-Modelltest](../port-adapters/tests/drawing-history.cjs)
kann zusätzlich ein wirklich projiziertes Webverzeichnis erhalten. Die
regulären Mac- und Tablet-Prüfungen führen die elf Historygruppen gegen die
Ergebnisse ihrer vollständigen Projektoren aus. Kanonischer SHA-256,
zugelassene Projektionsänderungen und bestehende Negativprüfungen bleiben
verbindlich.

## Zehn neue Speicherszenarien

Jedes Szenario läuft separat gegen beide Desktop-Anwendungen. Neben dem
kompletten Zeichenmodell werden ein zweites Blatt und eine unabhängige Notiz
mit Unicode-Text auf unveränderten Inhalt geprüft.

| Szenario | Geprüftes Verhalten |
| --- | --- |
| Drehung, Undo der Drehung, Undo des Strichs | Beide Undo-Schritte erzeugen nach vorherigem Speicher-ACK einen neuen automatischen Save; das leere Blatt bleibt nach Neustart leer. |
| Redo nach gespeichertem Undo | Speichern und ACK erhalten die laufende History; Redo stellt exakt einen Strich und anschließend die gedrehte Geometrie wieder her. |
| Zwei identische Striche | Gleich aussehende Striche bleiben getrennte Aktionen; gespeichert und geladen werden genau einer beziehungsweise genau zwei. |
| Zeichenattribute | Farbe, Strichbreite, Druckwerte, Federwinkel und Koordinaten bleiben nach Drehung, Undo, Redo und Wiederöffnen erhalten. |
| Blattwechsel und Leeren | Undo von Replace/Clear und anschließendem Strich stellt das richtige Blatt einschließlich Größe und Geometrie wieder her. |
| Geladene Striche | Nach Neustart ist Redo leer; bereits gespeicherte Striche bleiben wie im Produkt vorgesehen einzeln per Undo bearbeitbar. Weitere Save/Reopen-Runden erhalten diese Daten. |
| Neue Aktion nach Undo | Ein neuer Strich verwirft den alten Redo-Zweig; zurückgenommene Striche tauchen auf der Datei nicht wieder auf. |
| Laufender Save und neue Undo/Redo-Schritte | Der erste Auftrag bleibt unverändert. Erst dessen passende Bestätigung gibt den neuesten wartenden Stand frei. Fremde, fehlende und alte ACK-IDs schließen keine aktuelle Speicheraktion ab. |
| Abgewiesener älterer Save | Der bereits bestätigte Dateistand bleibt erhalten; der Wiederholungsversuch schreibt den neuesten Undo-Stand. Eine verspätete alte Erfolgsbestätigung beendet den Retry nicht. |
| Datei geschrieben, ACK verloren | Nach Ablauf der echten Anwendungs-ACK-Frist und Undo muss sogar das gesamte vorher bestätigte Buch bytegleich erneut gesendet werden. Erst das passende neue ACK beendet die Aktion. |

## Aussagekraft der Prüfumgebung

Der geprüfte Text stammt aus der echten `speichern`-Nachricht der Anwendung.
Der Test schreibt diesen UTF-8-Text in eine isolierte temporäre Datei, liest
ihn zurück und startet eine neue JSDOM-/Anwendungsinstanz mit exakt diesen
Daten. Die in der Anwendung vorhandenen Canvas- und nativen Schreibschnittstellen
haben Testdoubles. Die Datei enthält ausschließlich synthetische Testdaten.

Die kritischen ACK-Fälle prüfen zusätzlich den echten Abschlussmechanismus
`nachDauerhaftemSpeichern`. Dadurch kann der testseitige Dateischreibvorgang
eine fehlerhaft vorzeitig abgeschlossene oder verworfene Speicherwarteschlange
nicht verdecken. Eine feste Testzeit hält Änderungszeitstempel konstant;
der Lost-ACK-Fall fordert ausdrücklich die Gleichheit des gesamten erneuten
Speichertexts mit dem zuvor bestätigten Text. Ein echter 120-Sekunden-Watchdog
verhindert einen scheinbaren Exit 0 bei dauerhaft ausstehenden Promises.

Ein unabhängiger Code-Review bestätigte die Assertions und Aufräumwege.
Die dabei gefundenen Lücken bei ACK-Abschluss, bytegleicher Rückkehr zum
alten Buchstand und echten Prozessfristen wurden vor dem Abschlusslauf behoben.

## Tatsächlich ausgeführte Prüfungen

Host: Linux, Node `v24.22.3`, Python `3.12.16`, JSDOM `26.1.0`.
Die bestehenden, hashgebundenen Zeitzonen-Assets, Übersetzungskataloge und
Projektorabhängigkeiten wurden über die vorhandenen Projektwerkzeuge erzeugt.

| Prüfung | Ergebnis |
| --- | --- |
| Neue Speichertests, korrigierte Windows-Quelle | **10/10 bestanden** |
| Neue Speichertests, korrigierte Linux-Quelle | **10/10 bestanden** |
| Gleiche neue Tests gegen das ursprüngliche Windows-Zeichenmodul | **9 erwartete Fehler, 1 bestanden**, Exit 1 |
| Gleiche neue Tests gegen das ursprüngliche Linux-Zeichenmodul | **9 erwartete Fehler, 1 bestanden**, Exit 1 |
| Bisheriger Historytest, zwei Desktopquellen und zwei aus dem Manifest abgeleitete Varianten | **44/44 Modellgruppen bestanden** |
| Bestehende `drawing-sheet.js`- und `drawing-pointerup.js`-Programme | Beide Programme bestanden, jeweils Windows und Linux; einschließlich vorhandener Zeichenblatt-Fehlerpfade |
| Bestehende `save-custom-regressions.js` | **14/14 bestanden** |
| Vollständiger Tablet-Projektor und anschließendes `--check` | Bestanden |
| Historytest gegen die tatsächlich erzeugte Tablet-Datei | **11/11 bestanden** |
| Regulärer Tablet-Webtest | **222/222 Checks bestanden**, darin die elf neuen Historygruppen |
| Mac `ProjectionTests.test_drawing_finish_projection_and_exact_renderer_commands` | Bestanden: vollständige Projektion, **11/11 Historygruppen**, bestehende Renderer-/Pointer-/Punktgrenzen und Drift-/Manifest-Negativfälle |
| Syntax und `git diff --check` | Bestanden |

Die Negativkontrolle ersetzt ausschließlich `zeichenblatt.js` durch die
unveränderte Datei aus dem oben genannten Basiscommit. Anwendung, Test und
generierte Voraussetzungen bleiben gleich. Die 18 Fehler entstehen in den
History-Speicherszenarien; der davon unabhängige Lost-ACK-Fall besteht bereits
vor dem Undo-Patch. Es handelt sich nicht um 44 unabhängige Plattformabnahmen.

Die maschinenlesbare Zusammenfassung mit einzelnen Speicherszenarien und
Quellprüfsummen steht in
[drawing-history-save-954-results.json](drawing-history-save-954-results.json).

## Gezielte Wiederholung

Nach den üblichen dokumentierten Webtest-Voraussetzungen (JSDOM und
generierte Zeitzonen-Assets) vom Repository-Stamm aus:

```bash
node port-adapters/tests/drawing-history.cjs
node magnolie-organizer-windows/tests/drawing-history-save.js
node magnolie-organizer-windows/tests/drawing-sheet.js
node magnolie-organizer-windows/tests/drawing-pointerup.js
node magnolie-organizer-windows/tests/save-custom-regressions.js

node Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs
node Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs --check
node Magnolie-Organizer-Android-Tablet-Beta/tests/web.test.cjs

python3 Magnolie-Organizer-macOS-Beta/tests/test_host.py \
  ProjectionTests.test_drawing_finish_projection_and_exact_renderer_commands
```

`MAGNOLIE_WEB` beschränkt die neuen Speichertests wie die bestehende
Desktop-Prüfumgebung auf ein einzelnes Webverzeichnis.
`MAGNOLIE_TEST_TRACE=1` zeigt die einzelnen Fälle;
`MAGNOLIE_DRAWING_SAVE_REPORT` schreibt ihre Ergebnisse als JSON.
Der reguläre Windows-Webrunner enthält den neuen Test. Die gesamte
Windows-Bau-/CI-Suite wurde in dieser Arbeit nicht ausgeführt.

## Verbleibende Grenzen

Die Arbeit belegt den JavaScript-Speichervertrag, History und das erneute
Laden aus tatsächlich geschriebenen Testbytes. Sie belegt keine nativen
GTK-, WebView2-, WKWebView- oder Android-Pakete, keine Verschlüsselung, keinen
atomaren Produktions-Buchschreiber und keine Pixelgleichheit. Der separate
Rasterbefund [#458](https://github.com/maik3531/Magnolie-Organizer/issues/458)
und seine bestehenden Prüfungen bleiben unverändert.

Dies ist ein geprüfter Quell- und Testvorschlag auf dem benannten Arbeitszweig.
Eine Übernahme nach `main` und eine Paketveröffentlichung sind damit nicht
erfolgt. #954 bleibt für die weitere Übernahme und native Abnahme offen.
