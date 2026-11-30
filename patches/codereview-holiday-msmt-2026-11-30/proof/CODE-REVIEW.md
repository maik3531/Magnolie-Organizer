# #860 – Unabhängiger Review der CZ-Produktintegration

**Ergebnis: kein blockierender Codebefund im geprüften CZ-Umfang.** Stand 30.11.2026, Reservierung 7277016741. Die tatsächlich gelesenen Produktdateien und Testdateien sind in `code-review-bindings.json` mit SHA-256 gebunden. Der Review hat keine Produktdateien oder Remotezustände verändert.

## Geprüfte Beziehungen

| Beziehung | Beobachtung am tatsächlichen Produktcode |
| --- | --- |
| Schulgebiet → öffentliche Abfrage | Python, C#, Swift und Kotlin wenden `publicRegionAliases` ausschließlich auf `public-holiday` an. Die beiden internen Prager Schulgebiete werden für die HTTP-Abfrage zu `CZ-PR`; gewöhnliche Bezirke behalten ihren bestehenden Code. |
| Öffentliche Antwort → Auswahl | Die Antwortprüfung verwendet den tatsächlichen Verwaltungs-Code. Ausgewählte Region, Abdeckungsnachweis und Fehlermeldungsquittung behalten den vom Nutzer gewählten Schulgebiets-Code. Vorhandene öffentliche Datensatzgebiete bleiben als Verwaltungsgebiete erhalten. |
| Schulquelle → genaue Schulregion | Der MŠMT-Abruf wählt weiterhin nach Land, Art, Region und Jahr. Zeilen behalten `sourceId`, kanonische Revision, stabile Datensatz-ID und `general-school-calendar`. Die Aliasauflösung verändert weder Schulquelle noch Schulregion. |
| Unbekannte Auswahl → Abruf | Die generierten 78 CZ-Gebiete stehen in der nativen Regionenauswahl. Die vier echten Einstiegspfade validieren dagegen. Die Prüfung liegt vor HTTP und gilt auch bei ausgeschalteten Schulferien. |
| Unveröffentlichtes Jahr → Quelle | Die School-Policy behält die Zuständigkeit. Ohne geeignetes verifiziertes Profil entsteht `unavailable`; kein Rückfall zum OpenHolidays-Schulferienendpunkt. Öffentliche Feiertage bleiben unabhängig. |
| Anzeige und Import → Alias | Beide Desktopfassungen übergeben die Datenart an `kalenderGebietGiltIn`. Nur `public-holiday` darf die explizite öffentliche Aliasrelation benutzen. Die beiden anderen Fälle – exakter Code und belegte Elternrelation – bleiben erhalten. |
| Alter Prager Schulcache → neue Auswahl | Alle CZ-`regionParents` sind leer. Ein alter `CZ-PR`-Schuldatensatz erhält deshalb keine neue Geltung in `CZ-PR-1-5` oder `CZ-PR-6-10`. Gespeicherte Altzeilen bleiben erhalten. |
| Arbeitszeitprojektion → Feiertag | `zeitKalenderProjektion` filtert zuerst mit `istGanzerGesetzlicherFeiertag` und der aktuellen Auswahl. Erst dann darf die öffentliche Aliasrelation die ausgewählte Region für die native Projektion ergänzen. Der gespeicherte Originaldatensatz wird nicht umgeschrieben. |
| Land → Regionen | Der generierte CZ-Ländereintrag enthält genau 78 eigene auswählbare Gebiete, kein zweites CZ-Land und kein „alle Regionen“. Der neue DOM-Test prüft Länderwechsel, Sprachwechsel und Wiederöffnung. |

## Generator und Quellenprofil

`verify-routing.py` importiert das vollständige aktuelle `tools/generate_holiday_catalog.py`. Es führt dessen regulären `--check`-Einstieg aus, vergleicht alle zehn generierten Dateien und prüft deterministische erneute Ausgabe. Es ersetzt die Produktvalidierung nicht durch eine Kopie.

Der finale Lauf mit der benannten CLI bestand **105/105 Prüfungen**:

- 17/17 historische Schulbereichsfälle aus bytegleich gesicherten Fixtures des Artefaktcommits `7bab368d8e0477c112598477fb88718d19af7947`; zusätzlich falsche Revision zurückgewiesen.
- 20/20 Aliasfälle durch die vollständige Generierungsfunktion: drei zulässige Konstellationen, 17 zurückgewiesene Mutationen. Dazu gehören unbekanntes Land, unbekannter oder nur in einer unselektierten Quelle vorhandener Ursprung, fremdes Land, Kette, Zyklus, Selbstziel und falsche Datentypen. Die protokollierten Ablehnungsgründe zeigen jeweils die tatsächlich betroffene Aliasprüfung.
- Exakter Vergleich aller 23 MŠMT-Intervalle mit den separat normalisierten Quellenfakten, aller 78 Gebiete und der beiden Prager Gruppen. Vier korrekt neu gehashte, aber fachlich falsche Kalender werden vom unabhängigen Faktenvergleich erkannt: vertauschte Praggruppen, Herbstintervall mit 28. Oktober, Sommerende fälschlich am 31. August und abgeschnittene Weihnachtsferien.
- Exakter Erhalt des vorherigen PL-Profils und seiner Policy; feste Bindung an den vor CZ eingefrorenen Routing-JSON-Hash `b0b3061a5b7b19b71a7918238ad1fadc872e4e9a43e499d5cdc396e9d25fd9a0`.
- Geprüfte Roh-JSON-Eingaben, Generatorobjekte und generierte Produktdateien blieben unverändert.

Die Verwaltungszuordnung `CZ-PR` ist zusätzlich im getrennten `region-identity-evidence.json` für beide internen Prager Schulgebiete ausdrücklich als `publicSubdivisionCode` dokumentiert. Die Generatorprüfung ersetzt diesen fachlichen Identitätsbeleg nicht. Auch künftig syntaktisch zulässige Aliasziele benötigen einen solchen Beleg.

## Unabhängige tatsächliche Python-Einstiegsprobe

Eine zusätzliche Read-only-Probe über den bestehenden AST-Harness `test_holiday_fetch_coverage.py` führte die tatsächliche Produktfunktion `feiertage_abrufen` mit synthetischen öffentlichen Antworten aus. **17/17 Fälle bestanden**; Einzelanfragen, Abdeckungsbereiche und Fehler stehen in `native-python-review.json`.

Geprüft wurden beide Prager Gruppen und ein gewöhnlicher Bezirk jeweils mit und ohne Schulferien, vier ungültige/fremde/uneindeutige Codes jeweils mit und ohne Schulferien sowie Landesauswahl und zwei nicht veröffentlichte Randjahre. Unbekannte Auswahlen starteten keinen HTTP-Abruf. Öffentliche Antworten blieben im Verwaltungsgebiet, während Quittungen die Auswahl und Schulzeilen ihre genaue MŠMT-Zuordnung behielten.

## Tests und Typisierung gelesen

Die neuen Prüfungen in `holiday-cz-msmt.js`, den Python-Mehrquellentests, dem C#-Fetch-Harness und den Swift-/Kotlin-Service-Tests wurden gegen die tatsächlichen Einstiegspfade gelesen. Sie prüfen passende und unpassende Gebiete, einzelne Frühjahrsperioden, getrennte öffentliche Coverage, Altcache-Erhaltung, Nachweisidentität, fehlende Quelle, Jahresgrenzen und Wiederöffnung.

Die neuen Swift- und Kotlin-Ausdrücke, optionalen Aliasfelder sowie C#-Signaturänderungen wurden gelesen; dabei wurde kein Typisierungsfehler festgestellt. Dieser Lesereview ist **kein Compilerlauf**. Die abschließende CI muss die exakte Kandidatenfassung kompilieren und die gebundenen Tests ausführen. Vorherige grüne Läufe dürfen dafür nicht als neue Plattformabnahme gelten.

## Begrenzte Aussagen

Dieser Review bestätigt den beschriebenen Quellen- und Gebietspfad. Er behauptet keine vollständige Einzel-Schulabdeckung, keinen Anbieter-Produktivimport und keine installierte Geräteabnahme. MŠMT-HTML und -PDF stammen von derselben Behörde; ihre Übereinstimmung ist keine zweite unabhängige amtliche Quelle.

Quellenlose Altdaten sind durch einen Quellenwechsel nicht inhaltlich verifiziert. Die neue Auswahl verhindert die uneindeutige Prager Schulvererbung; sie führt keine allgemeine Altbestandsmigration oder Quarantäne aller historischen CZ-Daten durch. Der bestehende Herkunftshinweis und das offene Monitoring bleiben erforderlich. `schoolCoverage` bleibt leer.

Zwei programmgesteuert ausgewählte Prager Schulgebiete können wie andere Mehrregionenabrufe zwei öffentliche Anfragen verursachen. Die Benutzeroberfläche bietet keine gemeinsame „alle Regionen“-Auswahl. Eine Verringerung dieser Abrufe wurde weder implementiert noch als Ergebnis behauptet; daraus folgt kein fachlicher Blocker für die vorliegende Auswahl.

## Gezielter Nachtrag: erwartete Setup-Gesamtzahl

Die anschließende Korrektur in `magnolie-organizer-windows/tests/setup-country-catalogs.py` betrifft ausschließlich den erwarteten Gesamtzähler und dessen Beschreibung: **861 → 939**. Die vollständige Gleichheitsprüfung `actual_regions == expected_regions` und die bestehenden Ausschlüsse bleiben erhalten; der Test wird dadurch nicht auf eine bloße Anzahlprüfung reduziert.

Die Zahl wurde unabhängig aus den aktuellen gebundenen Daten und durch Lesen der tatsächlichen Python-Setup-Listen bestätigt: **51 DACH + 794 bisherige Anbietergebiete + 16 polnische + 78 tschechische Auswahlgebiete = 939**. Die separat geprüfte generierte Teilmenge bleibt korrekt bei **888**.

Ein SHA-256-Abgleich aller 16 zuvor gebundenen Produkt- und Testdateien zeigt keine Änderung an diesen Dateien. Der korrigierte Setup-Test ist zusätzlich in `code-review-bindings.json` gebunden. Dieser Nachtrag führte ausschließlich die gezielte Listen-/Zählerprüfung und den Hashabgleich aus; die vollständigen Generator-, Quellen- oder Plattformtests wurden dafür nicht erneut ausgeführt. Keine Produktdatei wurde durch den Reviewer geändert.
