# #785 / #121 – ExactBook-Zeichenquotierung, 24.12.2026

Basis main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0; Originaldatei magnolie-organizer-macos/ImportHelper/archive_exact_book.py Gitblob 808f3db83f37568dc28a051740811e27929df210, Kandidat ead71c320031fadca46fe69e432fd3668d2be572. Der Pfad fehlt am veröffentlichten Tag v2.0.34 (404); keine Behauptung über einen bereits veröffentlichten Mac-ExactBook-Pfad.

Eigenständiger kleiner Performance-Patch für den Python-Teil, unabhängig von den zwei Swift-Optimierungen. Regex-Substitution abschnittsweise statt vieler Generator-/UTF16-Encoding-/Bytearray-Operationen. UTF-16-Codeeinheiten werden aus dem Skalar berechnet; isolierte Surrogate weiterhin per str.encode abgelehnt. Keine globale Cache-Datenhaltung, unveränderte Canonicalisierung, Schlüsselordnung, Nummerntokens, Hash-, Token- und Größenprüfungen. ASCII ohne Escape wird unverändert weitergereicht. Emittierte Fragmente weiterhin höchstens 65536 Zeichen/ASCII-Bytes; bei Escapes maximal 5461 Skalare pro Unterabschnitt (12 Bytes pro supplementary scalar).

## Reproduktion
Vollständigen Originalblob lokal exakt rekonstruiert, isolierten Hunk angewandt. git apply --check, Anwendung, cmp zum geprüften Kandidaten, git apply -R --check, Rücknahme und cmp zum Original bestanden. Python 3.13.5 Linux, probe.py extrahiert ausschließlich die tatsächlichen _quoted/_parts-Funktionen beider vollständigen Dateien mit AST; kontrollierter _Number-Doppeltyp und echte Python-Standardbibliothek. Aufruf: python -u probe.py before.py after.py.

Ergebnisse in results.log: unabhängige feste Escapesequenz; alle 1.112.064 gültigen Unicode-Skalare bytegleich, SHA256 5db9277fd10570944f34725e30cb828fe3914f6db65bc932f1005f85388c9fc0; sechs Grenzen 5460/5461/5462/65535/65536/65537; je drei ungültige Surrogatfälle verworfen; verschachtelte Daten, UTF16-Schlüsselordnung und lexikalische Zahlenwerte bytegleich. Geprüfte maximale Fragmentgröße <=65536. Drei Runden je Variante in gleicher Reihenfolge, Hash der vollständigen Ergebnisse jeweils gleich:

| Datensatz | Vorher (Median s) | Nachher (Median s) |
| --- | ---: | ---: |
| 1.000.000 ASCII-Zeichen | 0.019685 | 0.019923 |
| 100.000 gemischte Zeichen | 0.227611 | 0.130991 |
| 99.999 Unicode-Zeichen | 0.559526 | 0.124565 |
| 2.000 synthetische Objekte | 0.092499 | 0.066111 |

Hostzeiten schwanken deutlich; keine präzise native Leistungszusage. Erste größere Probe endete am Zeitlimit ohne Log; endgültiger kleinerer Durchlauf vollständig, Zwischenvariante mit kurzen reinen ASCII-Chunks verworfen (Mehraufwand). Kein vollständiges read_exact_book, Token-/Hash-Gate, realer Helper, Windows-.NET-Originalencoder, installierter Mac, Import/Restore/AEAD oder native CI ausgeführt. Vor Produktübernahme reguläre ExactBook-Tests, Helper-Projektion und native Importabnahme separat. Kein Produktmain/Release.

SHA-256 Patch 04234babc5638ac6005ed0ba2f1bb9b66ef32efcc169c1becaa4796e8f812b39; Probe 965c546cb94b390d0250f3368bb702bca9033547ee5dcd0233299ec635dd561e; Log 3b30eb1a87a5e94b62a3febb37403047e5df6dcbd94fffbf1e4098944e95dd3a.
