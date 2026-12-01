# #860 – Schulbereich darf beim Jahreswechsel nicht wechseln

Basis 41fd5458ba5a120131de44f218b610a6ab05269d; Generatorblob 3cf874029f5218239bde18572c6d9e94e0a300e8. Die bestehende Sperre für verschiedene aktive Schulbereiche greift nur bei Schnittmenge der Quelljahre. Zwei verifizierte Profile mit identischer Gebietsauswahl, aber verschiedenen exklusiven Schularten und disjunkten Jahren werden akzeptiert. Der unveränderte Router wählt je Jahr ohne Schulartselektor. Das ist eine Lücke vor weiteren Quellenfreigaben, kein Nachweis falscher aktuell aktivierter PL/CZ-Daten.

Minimaler Generatorpatch: dieselbe regionale oder nationale Auswahl darf bis zur expliziten Schulbereichsauswahl nur einen aktiven scope haben, unabhängig vom Jahr. Andere Quellen desselben scope, getrennte Regionen, nicht verifizierte Kandidaten und Feiertagsquellen bleiben zulässig. Keine Registry-Änderung, keine Aktivierung und keine Änderung an Produkt-main. Die separate Regional-Aktivierungssperre wird nicht aufgehoben. Kein Ersatz für persistente Schulbereichsauswahl oder historische Scope-Migration.

## Tatsächlicher lokaler Nachweis

Exakt übertragener vollständiger Funktionsabschnitt validated_routing einschließlich Imports bis vor validated_catalog, 11.730 Zeichen, Gitblob 064835084b89693c49eb8b9956ca222fed7bfac3 stimmt mit dem aus der entfernten Originalquelle erzeugten Blob überein. Kandidatenabschnitt 4fd400296fe2c18ea83beb7fb81846a665158ea3 ebenfalls byteidentisch. Sieben unittest-Methoden mit synthetischem Regionsverzeichnis und synthetischen Profilen; unveränderte Funktion 5/7, exakt die zwei neuen negativen Fälle scheitern; Kandidat 7/7. Kein vollständiger Repository-Checkout, kein nativer oder installierter Test, kein echter Quellenabruf. Patch vorwärts/rückwärts im lokalen Abschnitt geprüft. Vollständige Generatorprüfung per separatem CI-Workflow vorbereitet; Ergebnis erst nach tatsächlichem Abschluss bewerten.

Patch SHA-256 daea7593985ca6f578039010e214b019f5c510298ffe56924308b8d74e7335fd; Gitblob 8d7c48b09b709a3a2af89cf58f1f5b5d4120b881; Testblob ac9b4d2bd70fd61298a4bdf50ce355854d4f7107.

Codex hat KMK-Originalbytes Sachsen bereits geprüft: [#860 Kommentar 7310550892](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7310550892), 7/7 Original-ICS-Datumsgrenzen laut Codex, kein eigener erneuter Abruf. Nächster Schritt: CI-Abschluss, gemeinsame Regionalstufen und Schulbereichsauswahl/Altbestandsmigration getrennt prüfen. Keine echten Quellen aktivieren, keine neuen Issues, kein Merge/Release.
