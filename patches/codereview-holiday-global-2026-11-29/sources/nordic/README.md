# Öffentlicher Nordic-Kalendernachweis — Refs #860

Dieses Paket enthält den eigenen reproduzierbaren Builder, den finalen dänischen/norwegischen Kalender-Shard, Quellenmetadaten, einen unabhängigen Prüfer und die ausgeführten Prüfnachweise. Es enthält **keine HTML-/PDF-Originale, extrahierten Quellentexte, Bilder oder Logos**. Die Daten sind ein abgegrenzter Nachweis zum Folgepatch vom 29. November 2026, keine automatische Zusage für spätere Kalenderjahre.

## Inhalt und Geltungsbereiche

- **Dänemark:** zehn benannte gesetzliche Feiertage je Jahr 2026/2027, acht zusätzliche Bankhinweise über beide Jahre und 14 veröffentlichte Ferienintervalle ausschließlich für Vejle.
- **Norwegen:** zwölf benannte gesetzliche Feiertage je Jahr 2026/2027, zwei Bankhinweise, 17 Schulintervalle und fünf Schulanfangs-/Schulschlussmerker. Die Schulintervalle gelten ausschließlich für die ausgewählte öffentliche Schulstufe in Oslo; eines davon, der Wahltag 13.09.2027, gilt nur für `NO-OSLO-GR`.
- Der 17. Mai 2027 trägt in Norwegen zwei gesetzliche Feiertagsnamen und zählt als **ein** Datum. Banktage und Schulmerker sind keine zusätzlichen Volltagfeiertage bzw. Ferienabzüge.
- Ausschließlich `publicCoverage: {"": [2026, 2027]}` erteilt nationale Jahresersetzungsberechtigung. Die drei Schulbereichscodes erteilen keine Berechtigung, lokale öffentliche Ergänzungen zu ersetzen. `schoolCoverage` bleibt leer.
- Die Jahreslisten `publicYears` und `schoolYears` bezeichnen Verfügbarkeit. Für Schulen reichen tatsächlich veröffentlichte Teile bis 2028; sie belegen keinen vollständigen landesweiten Kalender.

Der unabhängige Prüfer importiert den Builder nicht. Er vergleicht gesondert geprüfte Erwartungen, regionale Ausschlüsse und konkrete Gegenbeispiele. Die Quellen- und Rechtehinweise stehen in `SOURCE_NOTICES.md`; der fachliche Bericht steht in `NORDIC_INDEPENDENT_REVIEW.md`.

## Öffentlicher Faktenmodus — keine Originalbytes benötigt

Aus diesem Verzeichnis, nur Python-Standardbibliothek:

```sh
python3 -B build.py --without-captures --check
python3 -B verify_nordic_independent.py --without-captures
python3 -B check_negative_controls.py
python3 -B verify_public_package.py
```

`build.py --check` vergleicht die deterministisch erzeugten Bytes mit dem finalen Shard und schreibt ihn nicht um. Der unabhängige Faktenmodus prüft sieben Gruppen und überspringt genau zwei Gruppen, die tatsächliche Quellbytes benötigen. Seine Ausgabe kennzeichnet dies ausdrücklich:

```text
source-byte verification not run (--without-captures)
```

Dieser Modus beweist **keinen** erfolgreichen Abruf und keine erneute Prüfung amtlicher Originalseiten. Ein unverändertes gespeichertes Quellhashfeld ist kein Ersatz für das Vorliegen der entsprechenden Bytes. `--without-raw` ist beim unabhängigen Prüfer weiterhin ein kompatibler Alias; die dokumentierte öffentliche Option heißt `--without-captures`.

Die negativen Kontrollen verändern ausschließlich temporäre Kopien des Shards. Sie müssen sieben Fehler erkennen: falsche Bankklassifikation, Wahltag auf die falsche Oslo-Schulstufe übertragen, eine um einen Tag verlängerte Feriengrenze, ein erfundener Ersatzfeiertag und jeweils eine zu breite Public-Coverage für die drei Schulbereichscodes. Der Quell-Shard bleibt unverändert.

## Vollmodus — tatsächliche lokal vorhandene Originale erforderlich

Ohne die Option `--without-captures` verlangen Builder und Prüfer die Originaldateien. Es gibt **keinen stillen Rückfall** auf den Faktenmodus. Der Pfad in `--captures-root` bezeichnet ein separat verwaltetes Verzeichnis, das die in `source-manifest.json` benannten `raw/...`-Dateien enthält:

```sh
python3 -B build.py --captures-root /path/to/local/nordic-source-archive --check
python3 -B verify_nordic_independent.py --captures-root /path/to/local/nordic-source-archive
```

Der Vollmodus prüft alle acht Originaldateien gegen Größe und SHA-256. Zusätzlich liest der unabhängige Prüfer die tatsächlichen Vejle-HTML-Tabellen und relevante Oslo-, Gesetzes- und Zentralbankaussagen erneut ein. Die dänischen Gesetzes-PDFs wurden im dokumentierten Fachreview gelesen; ihr Originalinhalt wird hier über die gesicherten Bytehashes gebunden. Das Skript behauptet keine erneute automatische inhaltliche PDF-Auswertung.

Quell-URLs, Abrufzeitpunkte, Originaldateinamen, Größen und Hashes stehen im Manifest. Die Originale sind nicht Bestandteil dieses öffentlichen Pakets. Neue Abrufe können abweichende Bytes liefern; ein solcher Unterschied verlangt eine erneute Prüfung und wird nicht automatisch akzeptiert. Volltextrechte werden durch dieses Paket weder übertragen noch als pauschal frei behandelt.

## Ausgeführte Nachweise

Alle folgenden Nachweise wurden **mit diesen öffentlichen Skriptkopien** erzeugt:

| Datei | Tatsächliche Aussage |
|---|---|
| `builder.full.log` | Deterministischer Shard-Abgleich mit acht lokal vorhandenen Originalen bestanden |
| `builder.facts.log` | Derselbe Byte-Abgleich ohne Originalprüfung bestanden; ausgelassene Prüfung ausdrücklich markiert |
| `nordic-independent.full.json` / `.log` | 9/9 Prüfgruppen einschließlich Originalbytes bestanden |
| `nordic-independent.facts.json` / `.log` | 7 Gruppen bestanden, 2 Quellgruppen ausdrücklich übersprungen |
| `negative-control-results.json` / `.log` | 7/7 absichtlich eingeführte Fehler erkannt; Originalkatalog unverändert |
| `capture-mode-guard.json` | Beide Vollmodi ohne Originale schlagen erwartungsgemäß fehl |
| `publication-manifest.json` | SHA-256 und Größe jedes öffentlichen Paketbestandteils; das Manifest nimmt sich selbst aus |

Die Vollberichte sind gespeicherte Ergebnisse einer lokalen Vollprüfung. Ihre Aufnahme macht Originalquellen weder öffentlich noch erneut verfügbar. Die Faktenberichte beanspruchen diese Originalprüfung nicht.

`verify_public_package.py` kontrolliert die explizite Dateiliste, sämtliche Paketdateihashes und die gegenseitige Bindung von Shard, Quellmanifest, Prüfer und Berichten. Nach einer bewusst geprüften Paketänderung kann das Manifest mit `python3 -B verify_public_package.py --write-manifest` neu erzeugt werden. Das verändert keine Quellen und erteilt keine zusätzliche Kalenderfreigabe.

Die Prüfungen betreffen die Quelldaten und ihre Ersetzungsberechtigungen. Native UI-/Laufzeittests, Produktintegration und Veröffentlichung werden im übergeordneten Patch separat nachgewiesen.
