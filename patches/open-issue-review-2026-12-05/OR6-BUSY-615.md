# #615 – OR6 Pencil-in und Busy: Aktualitätsabgleich 06.12.2026

Basis: [main 1621618ce8307cc862e476506546d058cfd73833](https://github.com/maik3531/Magnolie-Organizer/commit/1621618ce8307cc862e476506546d058cfd73833), [v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b](https://github.com/maik3531/Magnolie-Organizer/releases/tag/v2.0.34); Notes v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a. 99 offene Issues, zweite Seite leer, keine offenen PRs. #614 und #616 geschlossen; #243/#578/#611/#569 getrennt offen. #615 mit beiden Kommentaren gelesen; keine aktive Implementierungsreservierung erkennbar. AGENTS, ARBEITSSTAND, letzte Übergabe, #113/#128/#691 gelesen. #691 LAN-Wartezweig auf main weiterhin mit versucht--, keine erneute Patchanwendung. Keine neue Implementierung oder Produkt-main-Änderung.

## Quellbindung

Sechs vollständige ausgewählte Dateien auf Tag und main blobidentisch:

| Datei | Git-Blob auf beiden Pins |
|---|---|
| contracts/or6-import.md | 884fe14bc76f419949b2f8256ed4e3b60d14bc97 |
| contracts/or6-native-appointment-overrides.json | 2605b6ad9ea3fa70695a0af47dbdc2d68d3b6221 |
| magnolie-organizer/bin/magnolie_or6.py | fe9b2c35d82253d720d9654e7d63efa33cc02e8e |
| magnolie-organizer-windows/Or6Codec.cs | 100ebf56638e86f800a28e214f14cbf9c74c6c6d |
| magnolie-organizer/pruefungen/test_or6_appointment_overrides.py | b35eb318be0847e14df91177ea3f78227e816624 |
| magnolie-organizer-windows/tests/Or6AppointmentOverrideTests.cs | 8be97324db5540f9bd42f4905bd0f7d3a41fbdb5 |

ExchangeCodec.cs ebenfalls identisch (94cd39abe53ca3afa663af3c1dd36d2af9ec946b). Linux-Hauptdatei Tag d7ba4fe35bd69e484597151c8bbd1ad126caccba, main f604d27f0442544df6ceeebdf1e12afb8a36fe34; die vier Funktionen _vevent_zeilen, _ics_roundtrip_anwenden, _ics_roundtrip, _prop_zerlegen auf beiden Pins exakt textgleich. Beide OR6-Reader setzen bei Einzelterminen vorlaeufig aus Feld 18; Common und Einzelterminprojektion bilden Feld 15 weder roh noch semantisch ab. Für bekannte Serienüberschreibungen sind 3/7/8/9/14 die bekannten abweichenden Felder; unterschiedliche Busy-/Pencil-Werte bleiben geschützt zurückgehalten. Der vorhandene genuine Negativtest erwartet null Termine und drei übersprungene Einträge. Native Fixture-Tests wurden nicht neu ausgeführt. Kein Beleg für neue Regression oder vollständige Metadatenabbildung.

## Tatsächlich ausgeführte Python-Methodenprobe

[probe.py](615-ics-transparency-probe.py) und [results.log](615-ics-transparency-results.log). Zwei wörtlich entnommene Methoden _ics_roundtrip und _ics_prop_roh, vollständig und ohne Produkt-Doubles; 18 synthetische Kombinationen (Einzeltermin/RECURRENCE-ID, CONFIRMED/TENTATIVE/CANCELLED, kein TRANSP/OPAQUE/TRANSPARENT). 18/18 bestanden. FNV1a32 über Funktionsquelltext ohne End-Whitespace: 1799 Zeichen 3c880393 und 377 Zeichen 35d3a304, mit auf main gelesenen Texten verglichen; diese Hilfsfingerprints sind kein kryptografischer Nachweis. Git-Blob und SHA-256 der ausgeführten Dateien separat gebunden:

- Probe Git-Blob e1e1c995f1822f69a508ab860c703b129106d63b, SHA-256 b517daa437d867308d56267fad51cf46b2fca4fb196aa548625ed3e090c5ac35.
- Log Git-Blob e5e2f7f63d67d665b87f365cb76a49591fbaa809, SHA-256 7f00a6ae4489b7ce90b68df31b9d488dfa103134591e853059aec0b42595def3.

Explizites TRANSP wird unabhängig vom Status auf der Rohdatenebene erhalten; fehlendes TRANSP wird dort nicht ergänzt. STATUS ist bei gewöhnlichem VEVENT ein separat erzeugtes Feld, bei Overrides bzw. CANCELLED wird es auch roh erhalten. Die gelesenen Exportfunktionen erzeugen aus vorlaeufig STATUS:TENTATIVE, nicht automatisch TRANSP. Windows analog im gelesenen Quellpfad; kein eigener C#-Lauf. Keine vollständige Import-/Exportkette oder Geräteprüfung behaupten.

## Semantik und verbleibende Grenze

[RFC 5545 §3.8.2.7](https://datatracker.ietf.org/doc/html/rfc5545#section-3.8.2.7): Ohne TRANSP gilt OPAQUE; STATUS:TENTATIVE allein macht einen Termin nicht frei. [HCL Domino C API – BookFreeTime/$BusyPriority](https://opensource.hcltechsw.com/domino-c-api-docs/howto/user_guide/Calendar_and_Scheduling/) unterscheidet im verwandten Notes-Produkt die UI-Markierung vom Feld der Busy-Time-Suche. Das belegt gerade NICHT die Bedeutung des binären OR6-Felds 15. Die frühere Originalhilfe und Korrelation in [#615](https://github.com/maik3531/Magnolie-Organizer/issues/615#issuecomment-6891647632) reichen daher nicht für ein allgemeines Mapping. Wenn native Pencil-in-Ereignisse frei sind, würde ein Export allein mit STATUS:TENTATIVE nach RFC die Zeit als blockiert darstellen; ob dieser Fall für OR6 zutrifft, ist nicht unabhängig belegt. Kein Fix auf Verdacht.

Nächster konkreter Nachweis, nur in bereits genehmigter Offline-Originalumgebung: synthetische Einzeltermine und eine verknüpfte endliche Serie, gleiche Uhrzeiten/Inhalte, Pencil aus/an/aus; je Zustand lokal Find Time / tatsächliche Verfügbarkeit sowie gegebenenfalls lokalen ICS-Export gegenprüfen, keine Einladungen/Konten/Netzwerk. Rohfelder 15/18, Schema, Serienlinks und unveränderte anderen Felder getrennt binden. Erst dann explizite Verfügbarkeit neben Vorläufigkeit abbilden, unbekannte Werte schützen; Python/C#/beide UI-Pfade und Export/Reimport mit positiven und negativen Fällen prüfen. Keine private Datei gelesen, keine VM gestartet. Lokaler Git-Zugriff scheitert an DNS, dotnet nicht vorhanden. Keine native OR6-/Windows-/Mac-/Tablet-Abnahme; kein Produktpatch. Die nächste unabhängige Neubewertung kann #611 betreffen, solange aktive Codex-Umfänge nicht überschnitten werden.
