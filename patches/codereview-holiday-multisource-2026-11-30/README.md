# Mehrere geprüfte Kalenderquellen – Review zu #860

## Stand und Zweck

Diese Lieferung setzt die Quellenentscheidung aus [#860, Kommentar 7273885147](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7273885147) als Produktpatch um. Sie liegt getrennt von Produkt-main. Ein weiteres Korrigieren einzelner OpenHolidays-Ferienwerte ist nicht die Standardlösung.

Die gemeinsame Auswahl entscheidet nach Datenart, Land, konkreter Region, Schulbereich und Jahr. Eine Quelle wird nur im ausdrücklich geprüften Bereich verwendet. `verified`, `unverified`, `blocked` und `retired` bleiben getrennt. Eine gesperrte Quelle behält ihre Policy; fehlende Freigaben aktivieren keinen stillen Rückfall auf einen ungeprüften Anbieter. Geordnete Alternativen müssen dieselben Eignungsprüfungen erfüllen.

## Erster produktiver Anwendungsfall: Polen

* **Schulferien:** veröffentlichte allgemeine Schulkalender des Ministerstwo Edukacji Narodowej (MEN), als geprüfter und versionierter Datenstand eingebettet.
* **Gesetzliche Feiertage:** der bestehende Onlineabruf bleibt getrennt. Erfolgreiche OpenHolidays-Antworten erhalten dadurch keine pauschale amtliche Qualitätsfreigabe.
* **Regionen:** genau die 16 bestehenden polnischen Regionskennungen mit belegter Zuordnung zu Namen/ISO-Codes. Die Auswahl und gespeicherte Einstellung bleiben unabhängig von der Sprache.
* **Festwasserzeichen:** bestehende eigenständige Kultur-/Regionsregeln; keine Ableitung aus dieser Schulferienquelle und keine Umklassifizierung von Advent, Festtagen oder Schulinformationen in gesetzliche Feiertage.

Der Datensatz umfasst 15 veröffentlichte Intervalle: Weihnachten 2025, die relevanten Grundferien 2026/2027 und ausschließlich veröffentlichte Winterferien 2028. Die drei Wintergruppen sind je Jahr und Region getrennt. Weihnachten 2025 endet am 31. Dezember, nicht am 1. Januar. `PL-LB`/`PL-LU`, `PL-PD`/`PL-PK` und `PL-SK`/`PL-SL` werden nach belegten Namen und ISO-Zuordnung behandelt, nicht aus den Buchstaben erraten.

MEN betrifft hier `general-public-school`. Besondere Schulkalender, bestimmte Einrichtungen, lokale schulfreie Tage und individuelle Schulplanung sind nicht vollständig abgedeckt. Deshalb bleibt **`schoolCoverage: {}`** auch für Jahre mit mehreren bestätigten Terminen leer. Ein positiver Termin ist keine vollständige Jahresfreigabe.

Die Ministeriumsveröffentlichungen werden in diesem Patch nicht bei jedem Benutzerabruf live als PDF geparst. Neue Stände müssen erneut gegen ihre Quellen geprüft, versioniert und in die gemeinsame Registry übernommen werden. Die Quellenangaben und ihr Prüfdatum werden im bestehenden Hinweis angezeigt.

## Herkunft und gespeicherte Einträge

Jeder neue verwaltete Ferienabschnitt trägt Quellenkennung, Revision, stabile Datensatzkennung und Schulbereich. Der native Abrufnachweis `quellen` bindet diese Daten an Land, Datenart, Region und Jahr. Datums- oder Übersetzungsänderungen können denselben belegten Datensatz aktualisieren. Ein Regionswechsel, eine andere Quelle oder ein anderer Schulbereich darf ihn nicht ersetzen.

Gemeinsame MEN-Termine werden als wirksamer Anwendungsbereich jeweils an die konkret ausgewählte Region gebunden. Die veröffentlichten Fakten selbst bleiben unverändert. Bestehende Mehrregionsdatensätze behalten nicht aktualisierte Regionen; neue verwaltete Datensätze werden nicht anhand bloß gleicher Namen oder Daten wieder zusammengeführt.

Fehlende, widersprüchliche, fehlgeschlagene oder veraltete Nachweise berechtigen weder zum Überschreiben noch zum Löschen. Allgemeine API-Jahresabdeckung kann keine verwalteten Quelldatensätze entfernen. Ein gewöhnlicher Fehler der getrennten Feiertagsquelle lässt vorhandene geprüfte MEN-Fakten nutzbar. Ohne solche Fakten bleibt ein Onlinefehler ein Gesamtfehler; Abbruch, Zeit- und Größenlimits bleiben wirksam.

**Quellenlose Altbestände bleiben ein offener Arbeitspunkt.** Sie werden als unbekannte Herkunft gekennzeichnet, bleiben aber sichtbar und werden weder automatisch als MEN verifiziert noch gelöscht. Das ist keine inhaltliche Quarantäne. Eine belastbare Übernahme fremder Provider-Identitäten benötigt einen ausdrücklich geprüften Abgleich.

## Aufbau und Wiederholung

Basis ist Produkt-main `8b319a8fa90a59f3124554b5275a3b340b1cdc62` plus der geprüfte Regionalpatch aus dem benachbarten Paket `codereview-holiday-regional-2026-11-30`. Dessen kombinierter SHA-256 lautet `8ba24948fc37f95989c742a4d43c7af5ac1074ceb72eaf411268488ea1fc8f2d`.

`product-source-manifest.json` bindet jede neue oder geänderte Produktdatei an ihre vollständigen Vorher-/Nachher-Hashes. `product-multisource-860.patch` enthält den zusätzlichen Produktstand. Nur bei drei generierten Datendateien wird die unveränderte, mehrere Megabyte große Einzeilen-Konstante nicht als Diff-Kontext wiederholt. Der geprüfte Anwender verwendet dafür `--unidiff-zero`, prüft jedoch vor und nach der Anwendung die vollständigen Dateihashes. Fachcode behält normalen Diff-Kontext.

In einem **frischen Arbeitsverzeichnis des benannten Reviewzweigs**:

```bash
python3 -B patches/codereview-holiday-multisource-2026-11-30/verification/apply-review.py --proof /tmp/holiday-multisource-proof
python3 -B tools/generate_holiday_catalog.py --check
python3 -B patches/codereview-holiday-multisource-2026-11-30/verification/verify-source-binding.py
```

Der erste Befehl materialisiert und prüft zunächst die unveränderten Regionalpatch-Teile, danach den Zusatzpatch. Er ist für ein sauberes Wegwerf-/Reviewverzeichnis bestimmt und bricht bei einer anderen Produktbasis ab.

Normalisierte Quellenfakten, Original-URLs, Abrufzeiten, Originalhashes und Reproduktionsskripte stehen unter `sources/men`. Vollständige Original-PDFs und extrahierte Volltexte werden hier nicht mitveröffentlicht. Die Kalenderrevision ist:

`415f6d9db3c61306f0752ccb057d12dcff4b66328ebce165982538adea256dd6`

## Prüfstand

Die lokalen Prüfungen umfassen die tatsächlichen Python-Abrufpfade, beide Desktop-Apps mit realem Cache-/Speicherharness, Quellfakten und Generator-Gegenproben. Die zugehörige Workflowdatei `holiday-multisource-860.yml` führt zusätzlich die tatsächliche C#-Bridge sowie die Swift- und Kotlin-Diensttests mit den jeweiligen Compilern aus. Ein vorbereiteter Testhost gilt nicht als ausgeführter Test.

**Abgeschlossen:** [CI-Lauf 46397276276](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46397276276) auf `ffa40f55861b0307aacfda733ff675ca3915dd50`, alle drei Jobs grün. 656/656 Desktopfälle, 113/113 Python-, 144/144 C#-Abruf-, 90/90 C#-Schulgruppen- und 62/62 Kotlin-Fälle; Swift 52 bestanden und ein ausdrücklich optionaler Live-HTTP-Skip. 373 Setup-/Katalogprüfungen über alle 20 UI-Sprachen bestanden. Native Compilerläufe sind zweimal belegt. Vollständige Logs, Quellbindungen und Grenzen stehen im [dauerhaften Prüfbericht](proof/VERIFICATION.md). Der anfänglich fehlgeschlagene MCP-Test und seine gezielte Korrektur sind dort ebenfalls erhalten.

Der Repository-Guard ist grün, einschließlich des vollständig geprüften Bereichs von Produkt-main bis zum finalen Prüfcommit. Der geprüfte Zusatzpatch umfasst 25 Dateien, SHA-256 `b8b626028ca0a6d8449a3c22a4acd7a46122db5852bc787aaa6c482398783d1c`. Die Lieferung bleibt eine Reviewübergabe in #860; weltweite Vollständigkeit, Produktübernahme und installierte Paket-/Geräteabnahme sind damit nicht abgeschlossen.

## Weiter offen und im Monitoring zu erhalten

* Übernahme des geprüften Patches durch Codex; kein automatischer main-Merge und kein Release.
* Herkunftsklärung und sichere Behandlung vorhandener quellenloser Ferien.
* Weitere geprüfte Quellenprofile nach Land, Region, Schulart und Jahr; insbesondere die in der Quellenstrategie benannten Alternativen.
* Wiederholte Quellen- und Plattformprüfungen sowie die verbleibenden kulturellen/regionalen Wasserzeichenfälle. Endlich viele grüne Testfälle beweisen keine weltweite Vollständigkeit.
