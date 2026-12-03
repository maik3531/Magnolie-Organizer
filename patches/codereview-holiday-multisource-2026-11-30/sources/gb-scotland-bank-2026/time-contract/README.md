# #860 – Zeitkalender-Vertrag und Notes (03.12.2026)

Basis `63d89cf928b5dd50ce599a80188da180b07c050d`. [Isolierter Vertragspatch](https://github.com/maik3531/Magnolie-Organizer/commit/2fbf1130cd7dcb09b85160cd3f943670b893a82f.patch), Reviewbranch `review/holiday-time-contract-860-20261203`, genau eine Markdown-Datei im Compare, Blob d3faa6f6347b81de2efe3b0b0020b4a93cdd1d99 → 67c6014e2120abf5b4c5d8aea85568372985bb63. Keine Produkt-/Transportänderung. Das deutsche Handbuch (po/de.po, 006d310da5fab82bfab89e86e5e08fc99716e7d1, Zeilen 2788/2854 und 8010–8063) dokumentiert bereits passende Geltungsbereiche; die alte Aussage ist nur im technischen Zeitvertrag aktiv bzw. als obsoleter PO-Eintrag auffindbar. Keine Änderung der Übersetzungen.

## Tatsächliche Prüfungen

* Beide aktuellen JS-Quellblobs und der aktuelle Katalog sind in producer-results.json gebunden. 14 Eingabeprojektionen (je 7), pro Fall tatsächliche volle Sync- und Monatsprojektion gleich, erwartete Feiertagsnamen geprüft. Ein echter schottischer Datensatz aus dem Katalog plus synthetische nationale, Schul- und Halbtagkontrollen. GB hat allowAllRegions=false; der künstlich gesetzte explizite Alle-Modus ist ein Vertrags-/Altzustandstest, kein Beleg eines angebotenen GB-UI-Schalters.
* In der lokalen Kotlin/JVM-1.9.0/JRE-21-Umgebung wurde die tatsächliche, mit git hash-object verifizierte ZeitKalender.kt (15166fd7ba129e3d9900b3c3b8b5a73d1fc8d46c) unverändert kompiliert. Mangels Projekt-Serialisierungsruntime wurde nur die Annotation durch einen lokalen Stub bereitgestellt. Aus den ausgegebenen Projektionen nachgebautes TSV plus Probe.kt: 32/32 Namens- und Datumsprüfungen, darin vier Legacy-Fälle. Kein Wire-JSON, keine FS1-Übertragung, kein Android-Druck-/Gerätetest. Die Zeilenobjekte werden aus den in producer-results.json dokumentierten Projektionen nachgebildet; keine Byte-Identität eines tatsächlichen Transports behaupten.
* Eigener erster Test griff versehentlich auf den älteren Reviewkatalog (fb20790fade754c403f4522b5f67e61c36305d5d) statt den aktuellen (8cc2b34395bd5b57cbb66de9bf695a01008a7007) zu. Nach Korrektur bestanden beide Produzenten. Separater diagnostischer Lauf mit der historischen parent-only-Zeile zeigt: Edinburgh-Projektion enthält diese Zeile nicht, Schottland schon. Die aktuelle Zeile trägt beide Codes ausdrücklich. Das ist ein beobachteter isolierter Eingabefall, noch kein reproduzierter Altbestand-/Importfehler. Keine künstliche Präfixhierarchie. Der echte Import-/Altbestandsabgleich und die Quellen-/Schulbereichsreservierungen bleiben getrennt.

## Reproduktion in einem autorisierten Checkout

```sh
node producer-probe.cjs /path/to/checkout > producer-results.json
git -C /path/to/checkout show 63d89cf928b5dd50ce599a80188da180b07c050d:magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/daten/ZeitKalender.kt > ZeitKalender.kt
git hash-object ZeitKalender.kt
kotlinc ZeitKalender.kt Serializable.kt Probe.kt -include-runtime -d probe.jar
java -jar probe.jar vectors.tsv
```

Der direkte Checkout blieb DNS-blockiert; Quelltext über GitHub geladen. Keine neue CI ausgeführt. Nächster Schritt: tatsächliche Import-/Altbestandsverarbeitung des historischen parent-only-Falls nur nach frischer Zuständigkeit; ansonsten nächster unabhängiger Quellenumfang. Vertragspatch bereit für Codex; kein Merge/Release. Keine neuen Issues, 71-Länder-Abdeckung offen.
