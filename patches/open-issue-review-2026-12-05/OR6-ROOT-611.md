# #611 – OR6-Bereichsbindung, 06.12.2026

Basis: [main 1621618c](https://github.com/maik3531/Magnolie-Organizer/commit/1621618ce8307cc862e476506546d058cfd73833); [v2.0.34](https://github.com/maik3531/Magnolie-Organizer/releases/tag/v2.0.34) @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1); direkte Notes v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, 1.0.22. Releases/Tags/Assets frisch gelesen, 101 offene Issues auf zwei Seiten, 0 offene PRs. Store 2.0.34.0 laut #113; F-Droid/Play nicht neu verifiziert. Fortsetzung, #615-Übergabe, AGENTS/ARBEITSSTAND und letzte #113/#128/#691-Kommentare gelesen.

## Quellen- und Zuständigkeitsabgleich

#611 samt beiden Kommentaren und Timeline gelesen; keine aktive Implementierungsreservierung erkennbar. #570 geschlossen: nur die echte gewöhnliche bestätigte Remove-/Reopen-Operation, nicht allgemeine Bereichserreichbarkeit. #612 geschlossen und anderer Task-Mappingumfang. #578/#243/#785 bleiben eigene Restthemen. Kein verknüpfter offener PR. Originalhilfe und unabhängige historische synthetische Umbenennung/Entfernung laut [#611/6866738543](https://github.com/maik3531/Magnolie-Organizer/issues/611#issuecomment-6866738543) und [#611/6891656309](https://github.com/maik3531/Magnolie-Organizer/issues/611#issuecomment-6891656309): sichtbarer Tabname ist nicht der native Bereichsname; eingebundener Bereich bleibt mit Ursprungsbuch verknüpft, Schreibrechte sind separat. Keine neue Originalprogramm-Ausführung und keine unabhängige Semantikbehauptung aus diesen historischen Kommentaren.

Sechs vollständige ausgewählte Tag/main-Dateipaare inhaltlich und Git-Blob-identisch:

| Datei | Blob |
|---|---|
| magnolie-organizer/bin/magnolie_or6.py | fe9b2c35d82253d720d9654e7d63efa33cc02e8e |
| magnolie-organizer-windows/Or6Codec.cs | 100ebf56638e86f800a28e214f14cbf9c74c6c6d |
| contracts/or6-import.md | 884fe14bc76f419949b2f8256ed4e3b60d14bc97 |
| contracts/or6-native-section-removal.json | 11ca2c0ed802c888b4d48764aede7f661cdfa20f |
| magnolie-organizer/pruefungen/test_or6_section_removal.py | a3d298a27333781dd8c95af2a45b9e1e5b47fbd3 |
| magnolie-organizer-windows/tests/Or6SectionRemovalTests.cs | 791ddf84495f3951666b97f79f958ea29dceebaa |

Der gewöhnliche Remove-Regressionsvertrag bleibt erhalten; die historischen nativen Tests wurden hier nicht erneut ausgeführt. Beide Reader prüfen Allokations- und Schemafeldgrenzen, aber der normale Entries-Pfad prüft keine allgemeine äußere Bereichserreichbarkeit. Python liest die 0x510-Notizfelder im _read_or6-Pfad aus dem allgemeinen Entries-Bestand; C# analog. Der besondere Planner-Root-Pfad ist nur für Planerfarbzuordnung, nicht eine allgemeine Notiz-Root-Auswahl. Keine pauschale Übertragung der Planner-Semantik.

## Tatsächlich ausgeführte lokale Methodenprobe

[611-root-probe.py](611-root-probe.py), [611-root-results.log](611-root-results.log): 7/7 Bedingungen an wörtlich entnommenem _Document-Teil (Konstruktor, u32/reference, _schema_fields, entries; Quelltextlänge 4759, FNV1a32 a1bc5b0d auf beiden Pins; die Hilfsfingerprintprüfung ist nicht kryptografisch). Testhost mit äquivalentem Fehler-/Wide-Helfer; der Wide-Helfer wird für diese Nicht-Planer-Fälle nicht benötigt. Vollständig künstlich erzeugte Minimalallokationen, nicht aus echten oder privaten Büchern: zwei gültige Notizdatensätze bleiben erhalten; als frei markierte erste/zweite Notizallokation wird jeweils ausgelassen; Änderung eines künstlichen Nicht-Planer-Metadatenplatzhalters ändert den Datensatzbestand nicht; fehlende oder freigegebene Schemaallokation wird abgelehnt; Aufruferpuffer bleiben bei erfolgreichen Parseaufrufen unverändert. Letzte Bedingung per Assertion in jedem erfolgreichen rows-Aufruf geprüft. Die Ergebnisse sind ein Parsergrenzen-Nachweis, **kein Nachweis**, dass der Platzhalter einen nativen abgetrennten Bereich darstellt oder ein Produkt-Datenschutzfehler reproduziert wurde.

Probe Git-Blob 9776d778b75923c534e27dd3e9053810aff0f13c, SHA-256 f08453c1cdd73a1da45db22ccbc26c3af44eaa0e8635b0bb51970b87b86a3075; Log Git-Blob b6bcaff936278ec53ab4083314a029ccc5cb0a4d, SHA-256 80f9856ab8d895e0d2cb43a51e96d6f4581192ed979210c6098afc6641eaeabb. Lokal ausgeführte Dateien und gesicherte Blobs per git hash-object abgeglichen. Lokaler Git-Netzzugriff scheitert an DNS; dotnet fehlt. Kein vollständiger Python-Importer-/C#-/Mac-/Tablet-/nativer Lauf. Keine VM, keine privaten Dateien, keine ausgeschlossenen Namen oder Payloads, keine externen Included-Buchpfade geöffnet.

## Rest und Empfehlung

#611 bleibt offen: unabhängig synthetischen Originalprogramm-Sollfall zu Include/Detach/Root-Erreichbarkeit herstellen, sofern autorisierte Offline-Referenz verfügbar; sichtbaren Tab, inneren Bereich, feste Containerreferenzen, tatsächliche Anzeige und unveränderte unabhängige Bereiche vergleichen. Keine Filter aus Namen, Namespace, Allokation oder künstlichem Metadatenplatzhalter erfinden; externen Dateipfaden nicht automatisch folgen. Erst bei belegtem Mapping Python/C# parallel korrigieren, mehrdeutige/fehlende Referenzen negativ prüfen und vollständigen Import/Export und native Abnahme separat durchführen. Kein neuer Produktpatch, kein Wiederöffnen #570.

Neu im Bestand #936 und #937: beide P1, ausdrücklich durch Codex reserviert. #936 große Originalvideos (50 MiB Einzelmitglied/400 MiB Manifest in bisherigem Format laut Issue), dauerhafter hashgebundener Wiederanlauf über WLAN/Fernweg; #937 fehlender automatischer Medienanstoß bei neuem bzw. bearbeitetem Original. Nur Thread-Nachweis, keine eigene Reproduktion oder konkurrierende Arbeit.
