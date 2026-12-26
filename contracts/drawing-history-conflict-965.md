# Zeichenblatt: Konfliktpatch für PR #965

Stand: **11.12.2026**. Zugeordnet zu [Issue #954](https://github.com/maik3531/Magnolie-Organizer/issues/954)
und [Entwurfs-PR #965](https://github.com/maik3531/Magnolie-Organizer/pull/965).

## Ausgangslage und Sicherung

Der ursprüngliche PR-Head ist `84f3bb119466c76957dcb699c1f540d61cf57338`;
seine Basis war `63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e`.
Beim Beginn dieser Arbeit fehlten bereits 69 main-Commits. Während der
Prüfung kamen zwei weitere hinzu. Der aktualisierte Stand enthält alle 71
bis einschließlich `a8bcac2376200a886537e0f38230f3ffcc6665f0`.

Der frühere Konfliktkandidat `c24e3f5ce763cfe351dd208302810e75152bccd3`
war bereits geprüft, aber nach zwei fehlgeschlagenen Ref-Updates noch nicht
über einen Branch gesichert. Er ist jetzt auf dem entfernten Zweig
[`backup/pr-965-conflict-20261211`](https://github.com/maik3531/Magnolie-Organizer/tree/backup/pr-965-conflict-20261211)
verankert; die Referenz wurde mit `git ls-remote` bestätigt. Die neue
Zusammenführung baut auf diesem Commit auf und erhält damit sowohl die
ursprüngliche PR-Historie als auch die frühere Konfliktauflösung.

## Zusammenführung und Erhalt fremder Änderungen

Der einzige manuell zu lösende Git-Konflikt betrifft `ARBEITSSTAND.md`.
Der #954-Abschnitt ist auf den aktuellen Prüfstand gebracht. Entfernt man
diesen einen Abschnitt, entspricht die Datei bytegenau dem aktuellen main.
Alle übrigen Arbeitsstand-Einträge sind erhalten.

Der Tablet-Webtest wurde ebenfalls auf beiden Seiten bearbeitet, ließ sich
aber automatisch zusammenführen. Sein Ergebnis entspricht bytegenau dem
aktuellen main plus den beiden ursprünglichen History-Aufrufzeilen aus dem
PR. Damit bleiben die sechs neuen DAV-Prüfungen aus #973 vollständig enthalten.

Die anderen sieben Produkt-/Testdateien des PR sind bytegleich zum alten
PR-Head: beide kanonischen Zeichenmodule, der Projektionshash, der
Save/Reopen-Test, seine Registrierung im Windows-Runner, der gemeinsame
Historytest und die Mac-Testintegration. Auch die beiden ursprünglichen
Prüfberichte bleiben unverändert als historische Nachweise erhalten.

Ein vollständiger Git-Tree-Vergleich kontrolliert jeden Pfad, Dateimodus und
Blob. Außerhalb der elf ursprünglichen PR-Pfade und der beiden neuen
Nachweisdateien stammen sämtliche Dateien exakt aus dem aktuellen main.
Es gibt keine zusätzliche Produktänderung aus dieser Konfliktbearbeitung.

## Tatsächlich ausgeführte Prüfungen

| Prüfung | Ergebnis |
| --- | --- |
| Save/Reopen gegen Windows-Anwendungsquelle | **10/10 bestanden** |
| Save/Reopen gegen Linux-Anwendungsquelle | **10/10 bestanden** |
| Gemeinsamer History-Modelltest | **44/44 Gruppen bestanden** |
| Vollständiger Tablet-Projektor und `--check` | **Bestanden** |
| Regulärer Tablet-Webtest | **228 Checks bestanden**, Exit 0 |
| Darin projizierte Tablet-History | **11/11 Gruppen bestanden** |
| Gezielter Mac-Projektionstest | **1 Test bestanden, 0 übersprungen**, Exit 0 |
| Darin projizierte Mac-History | **11/11 Gruppen bestanden** |
| Neue main-Änderungen gegenüber dem bestandenen Lauf | **Alle 84 erzeugten Tablet-Dateien bytegleich** |
| Unabhängiger Code-Review | **Keine offenen Codeblocker** |

Der Save/Reopen-Lauf prüft echte JavaScript-Speicheraufträge, eine temporäre
UTF-8-Datei und frische Anwendungsinstanzen. Abgedeckt sind unter anderem
Undo/Redo nach Drehung, identische Striche, Zeichenattribute, Replace/Clear,
neue History-Zweige, laufende Speicheraufträge, alte oder fremde ACKs,
Schreibfehler und verlorene ACKs. Die beiden `anwendung.js` hatten sich seit
der ursprünglichen PR-Basis geändert; deshalb wurde dieser Integrationstest
erneut ausgeführt.

Die vollständigen Laufprüfungen erfolgten nach der Zusammenführung mit
`62225995c03391d4f95093e6a867fd3b5e9431a2`. Die anschließend übernommenen
zwei main-Commits betreffen sieben native Tablet-Kotlin-/Manifestdateien.
Alle erfassten Web-, Test- und Projektor-Quellprüfsummen sind unverändert.
Der erneut ausgeführte Tablet-Projektor und die Prüfung der tatsächlich
geschriebenen Bytes bestätigen unveränderte Ausgaben. Die neue Dokumentation
verändert den Projektions-Eingabehash, nicht die geprüften Webdateien.

Der alte Bericht vom 09.12.2026 nennt 222 Tablet-Checks. Die jetzt tatsächlich
bestandenen **228** setzen sich aus diesem Prüfbestand und den sechs neu
gezählten DAV-Prüfungen zusammen. Die frühere Negativkontrolle und die
zusätzlichen unveränderten Pointer-/Speichertests wurden nicht als neue
Testergebnisse ausgegeben.

Umgebung: Linux-Host, Node `v24.24.0`, Python `3.12.16`, JSDOM `26.1.0`.
Die fehlenden 19 Linux-Kataloge wurden mit dem vorhandenen PO-Generator und
GNU `msgfmt` `0.23.1` einschließlich Formatprüfung erzeugt. Die fest gebundene
Mac-Importabhängigkeit wurde mit dem vorhandenen, hashprüfenden
`project_import_helper.py --prepare-dependencies` vorbereitet. Beide
anfänglichen Voraussetzungenfehler sind von den anschließend bestandenen
Läufen getrennt; kein Test wurde dafür abgeschwächt oder übersprungen.

Die [maschinenlesbaren Ergebnisse](drawing-history-conflict-965-results.json)
enthalten Quellbindungen, einzelne Save/Reopen-Szenarien, Befehle und
Prüfergebnisse.

## Wiederholungsbefehle

Nach den bestehenden Projektvoraussetzungen für Kataloge, Zeitzonen-Assets,
JSDOM und die Mac-Importabhängigkeit vom Repository-Stamm aus:

```bash
node port-adapters/tests/drawing-history.cjs
node magnolie-organizer-windows/tests/drawing-history-save.js
node Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs
node Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs --check
node Magnolie-Organizer-Android-Tablet-Beta/tests/web.test.cjs
python3 Magnolie-Organizer-macOS-Beta/tests/test_host.py \
  ProjectionTests.test_drawing_finish_projection_and_exact_renderer_commands
```

## Aussagegrenzen

Canvas und nativer Buchschreiber sind in diesen Hosttests Testdoubles.
Die Ergebnisse belegen keine installierten Windows-, Linux-, Mac- oder
Tablet-Pakete, keine native Verschlüsselung, keinen atomaren Produktionsschreiber
und keine Pixelgleichheit. [#458](https://github.com/maik3531/Magnolie-Organizer/issues/458)
bleibt als Rasterbefund getrennt. Die vollständige Windows-CI ist eine
zusätzliche Prüfung; ein gesicherter Branch ersetzt ihren Abschluss nicht.

Diese Arbeit aktualisiert und sichert den Konfliktpatch des vorhandenen
Entwurfs-PR. Eine Übernahme nach `main` oder Paketveröffentlichung gehört
nicht zu diesem Schritt.
