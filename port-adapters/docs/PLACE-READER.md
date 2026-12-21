# Begrenzter GeoParquet-Leser für Overture Places

`place-reader.js` liefert eine Funktion `openRegion` für
[`portPlaceProvider`](PLACE-PROVIDER.md). Sie ist für einen isolierten,
beendbaren Worker vorgesehen. Die Erstellung im DOM-Kontext wird abgewiesen.
Es gibt keine Registrierung an der Oberfläche, keinen eingebauten Transport,
keine Installation und keine automatische Auswahl eines Releases.
Dieser Stand enthält den Leser und seine synthetische Probe. Worker-Adapter,
Ortsauflösung, fester Decoder und nativer Host sind für den späteren Anschluss
vorgesehen. Das Beispiel setzt vom Host bereitgestellte Abhängigkeiten voraus.

```js
const openRegion = portPlaceReader({
  catalog, transport, verifyFooter,
  decoder: { parquetMetadata, parquetReadObjects, compressors },
  limits: { requests: 64, bytes: 32 * 1024 * 1024 } // Beispiel: Grenzen senken
});
const provider = portPlaceProvider({ resolve, standardOrt, openRegion });
const rows = await provider.search(auftrag, { signal });
```

`signal` ist ein verpflichtendes AbortSignal des Hosts mit Abbruch und
Zeitlimit. Der Suchkern prüft den Ort vor dem Öffnen einer Region. Pro Anfrage
entstehen ein eigener Index und eigene Zähler. Der Transport erhält weder
Suchtext noch Koordinaten. Partitions- und Bereichsauswahl lassen trotzdem
Rückschlüsse auf die gesuchte Region zu.

## Vertrauensgrenze beim Host

1. Der Host prüft und fixiert einen vollständigen STAC-Datenstand für
   `places/place` einschließlich aller Items. Die Root-Angabe `latest` ist
   kein Vertrauensnachweis. Release, Collection, Item-Zuordnung, vollständige
   Abdeckung, zugelassener Speicherort und unveränderliche Objektversion
   müssen vorab feststehen. Aus den geprüften Daten wird ausschließlich
   folgende Projektion übernommen:

   ```js
   const catalog = {
     release, // YYYY-MM-DD.N
     fileCount: collection["partition:file_count"],
     rowCount: collection["table:row_count"],
     parts: items.map(item => ({
       id: item.id, bbox: item.bbox, size: item.assets.aws["file:size"],
       rows: item.properties.num_rows, groups: item.properties.num_row_groups
     }))
   };
   ```

   Das Profil verlangt fortlaufend sortierte fünfstellige IDs ab `00000`,
   maximal 256 Dateien, 16 GiB, 100 Millionen Zeilen und 2.048 Gruppen je
   Datei. Anzahl und Zeilensumme müssen stimmen. Rechtecke sind nicht
   umschlagende `[west, süd, ost, nord]` in WGS84. Der Leser kann eine
   gefälschte, zu kleine Ausdehnung einer übersprungenen Datei nicht erkennen.
   Für den späteren Linux-Anschluss muss der Host außerdem `pinnedIds`
   als nichtleere Liste eindeutiger freigegebener IDs liefern,
   die aus diesem vollständigen Katalog stammen. Die Liste muss bei der Übergabe erhalten bleiben.
   Sobald eine ausgewählte Datei fehlt oder der Suchkreis gar keine Datei
   trifft, scheitert die Anfrage vor dem ersten Abruf mit `UNSUPPORTED_REGION`.
   Der native Host muss ungeprüfte IDs zusätzlich bei jedem einzelnen Abruf sperren.

2. `transport({ release, id, start, end, signal })` liest genau `[start,end)`.
   Nur native, unabhängig geprüfte IDs und Offsets sind zulässig. Keine URL,
   Pfade oder HTTP-Optionen vom Renderer akzeptieren. Der Host muss die
   Zuordnung zur fixierten Datei erzwingen, Weiterleitungen ausschließen,
   Größe, Zeit und Parallelität schon beim Empfang begrenzen und Abbruch
   unmittelbar umsetzen. Eine ungeprüfte Range-Bridge darf nie für die
   Weboberfläche freigegeben werden. Antwortformat:

   ```js
   ({ status: 206, headers: [
     ["Content-Range", `bytes ${start}-${end - 1}/${size}`],
     ["Content-Length", String(end - start)]
   ], body }) // Uint8Array
   ```

   Unveränderte Headerpaare inklusive Duplikaten liefern. Höchstens 64
   Paare und 8 KiB. Doppelte Bereichs-/Längenangaben, Transfer- oder
   Inhaltskodierung, ein anderer Status, eine andere Objektgröße oder eine
   abweichende Bytezahl führen zum Fehler. Eine 200-Antwort muss bereits
   nativ vor dem Puffern abgelehnt werden.

3. Der Leser fordert zunächst die letzten acht Bytes mit Längenfeld und
   `PAR1`, anschließend den begrenzten Metadatenbereich an. Vor der
   Dekodierung muss `verifyFooter({ release, id, footer, signal })` den
   **gesamten Footer einschließlich der acht Abschlussbytes** als `Uint8Array`
   anhand einer unabhängig vertrauenswürdigen Referenz bestätigen. Nur
   `true` genügt. Die zugehörigen Datenbereiche müssen nativ an dieselbe
   unveränderliche Version gebunden sein. Die Bereichsprüfung allein belegt
   keine Authentizität.

4. `decoder` ist eine vertrauenswürdige Injektion mit Hyparquet-Schnittstelle.
   `parquetMetadata(ArrayBuffer)` arbeitet synchron; `parquetReadObjects`
   bekommt Metadaten, eine speicherbasierte `file.slice(start,end)`, die
   sieben Kernspalten und vorhandene Kontaktspalten, `rowStart`, exklusives `rowEnd` und den begrenzten
   `compressors.ZSTD(bytes, maxOutputLength)`. Der Codec muss die Ausgabegröße **vor**
   der Allokation erzwingen und Zstd-Fenster, verschachtelte Werte und
   sonstige interne Puffer begrenzen. Der Adapter prüft deklarierte
   Gruppengrößen und das kumulierte Seitenbudget vor dem Codec sowie die
   tatsächliche Rückgabelänge. Er ersetzt keine Speichergrenze des Workers.
   Synchron laufenden Fremdcode kann nur der Host durch Beenden des Workers
   unterbrechen. Er muss auch bei wiederholten Anfragen Gesamtbudgets setzen.

   **Leere Dictionary-Seiten:** Hyparquet kann bei vollständig leeren Spalten
   eine unkomprimierte Seitengröße von `0` melden. Der Reader gibt dem
   injizierten Codec dann eine positive Obergrenze von **einem Byte**, die er
   vollständig vom Gruppenbudget abzieht. Der Codec muss auch diesen Frame
   dekodieren. Nur eine Ausgabe von exakt null Bytes wird akzeptiert. Für
   alle anderen Seiten entspricht die Obergrenze der deklarierten Größe.
   Das zweite Argument kann direkt als `maxOutputLength` an Node 22
   `zstdDecompressSync` gehen. Die Begrenzung des Zstd-Fensters bleibt nötig.

## Anforderungen an den späteren Worker-Decoder

Der folgende Entwurf beschreibt den separaten Decoder und seine zusätzlichen
Prüfungen. Weder der gezeigte Import noch die Worker-Anbindung sind hier
verfügbar. Die Grenzen des Lesers selbst stehen im Abschnitt „Auswahl,
Lesegrenzen und Fehler“.

Im späteren festen Worker-Einstieg einmal je Auftrag erzeugen:

```js
import { portPlaceDecoder } from "./place-decoder.mjs";
const decoder = portPlaceDecoder({ hyparquet, fzstd });
portPlaceWorker(self, {
  portGermanLocalityResolver, portPlaceReader, portPlaceProvider, decoder
});
```

`hyparquet` liefert `parquetMetadata` und `parquetReadObjects`, `fzstd`
die Klasse `Decompress`. Beide Modulobjekte kommen ausschließlich aus
geprüften statischen Imports des Worker-Bündels. Der Adapter importiert keine
Drittquelle. Es gibt keinen Umschalter, keine Auswahl per Suchauftrag und
keinen Rückfall auf einen anderen Codec. Die generische Injektion am Leser
bleibt für bestehende Testdoubles erhalten. Den Produktionsworker nur mit
dem vollständigen Adapter verdrahten.

**Vertrauensgrenze:** `parquetMetadata` darf nur der Leser nach unabhängiger
Prüfung des gesamten Footers aufrufen. Der allgemeine Thrift-Parser von
Hyparquet läuft hierbei bereits auf den authentisierten Daten. Der Decoder
prüft selbst keinen Hash. Er akzeptiert für die Zeilendekodierung nur das
Metadatenobjekt derselben Instanz und genau eine vollständige Gruppe.
Die Metadaten bleiben im vertrauenswürdigen Worker. Pro Datei ergänzt der
Leser `websites` und `emails` unabhängig voneinander, sofern vorhanden.
Je Wurzel ist ausschließlich ein Blatt `list.element` vom Typ `BYTE_ARRAY`
zulässig. Für alle ausgewählten Spalten gelten dieselben gemeinsamen Budgets.

1. Alle projizierten Blätter aus dem Footer bestimmen, private Kopien der
   Chunks anlegen und **alle** Header und Framegrenzen prüfen, bevor der
   erste Entpacker läuft. Nur Compact-Thrift mit festen Tags, kurzen
   Feldnummerndifferenzen und beschränkten Varints; keine Listen, CRC,
   V2- oder Indexseiten. Genau der Dictionary- und erste Datenoffset aus dem
   Footer, höchstens ein vorangestelltes PLAIN-Dictionary. Die Datenseiten
   müssen zusammen `num_values` ergeben. Header plus komprimierte bzw.
   expandierte Nutzdaten müssen jeweils die vollständige Footergröße ergeben.
2. Nur ein Zstd-Frame pro Seite, keine externen Dictionaries, Prüfsummen,
   reservierten Bits, 64-Bit-Größen oder angehängten Frames. Eine vorhandene
   Inhaltsgröße muss exakt passen. Die Streaming-Schnittstelle muss je Block
   einen begrenzten Ausgabeteil und abschließend eine leere Endmeldung
   liefern. Auch ein leeres Dictionary wird geprüft und entpackt: exakt
   null Ausgabebytes, mindestens ein Byte Budget. Andere leere Seiten scheitern.
3. Vor `hyparquet.parquetReadObjects` auch alle entpackten Nutzdaten prüfen.
   Nur V1, RLE für Repetitions- und Definitionslevel, PLAIN oder
   RLE_DICTIONARY für die Daten; BYTE_ARRAY, FLOAT, DOUBLE, INT32 und INT64.
   Jeder Levelstrom muss seine Längenangabe exakt verbrauchen. RLE-Läufe
   dürfen die verbleibende Anzahl nicht überschreiten, auch wenn Hyparquet
   das Zielarray vergrößern würde. Nur der letzte Bitpack-Lauf darf bis zu
   sieben Nullwerte als Füllung enthalten. Levelgrenzen kommen aus dem Schema;
   die Zeilenzahl aus den Repetitionen muss stimmen. Die Definitionen bestimmen
   die Zahl der vorhandenen Werte. PLAIN-Längen, Dictionary-Größe, Bitbreiten
   bis 17, Indizes und die kumulierte Länge der referenzierten Werte prüfen.
4. Hyparquet erhält nur die geprüften Kopien mit genullten Lücken und einen
   internen Codec, der jede geprüfte Seite einmal anhand von Eingabebytes und
   Ausgabelänge zuordnet. Keine zweite Dekompression. Vom Aufrufer gelieferte
   Codec-, Parser- oder Filteroptionen werden nicht weitergereicht. Der
   Adapter führt das Seitenbudget intern; die vorgelagerte Reservierung des
   Lesers je Gruppe und Suche bleibt bestehen.

| Zusätzliche Obergrenze des festen Adapters | Maximum |
|---|---:|
| Werte je Blatt / zusammen je Gruppe | 100.000 / 800.000 |
| Komprimiert je Blatt / je Gruppe | 2 MiB / 8 MiB |
| Expandiert einschließlich Header je Blatt / je Gruppe | 1 MiB / 6 MiB |
| Seiten je Blatt / Gruppe; Header je Seite | 128 / 1.024; 64 KiB |
| Zstd-Fenster je Frame / Summe je Gruppe | 8 MiB / 64 MiB |
| Zstd-Blöcke je Frame / Gruppe; Blockgröße | 2.048 / 8.192; min(Fenster, 128 KiB) |
| Referenzierte Dictionary-Nutzbytes je Gruppe | 32 MiB |
| An Hyparquet kopiert / für Seitenvergleich belastet je Gruppe | 8 MiB / 32 MiB |

Grundlage für die Wahl: vorliegende Offline-Auswertung der vier Footer
mit 2.048 Gruppen einschließlich der erweiterten Projektion, maximal 79.571
Werte je Blatt, 740.915 je Gruppe und 4.453.415 expandierte Bytes je Gruppe.
Footer allein belegen weder die Kompatibilität aller Seiten noch den RAM-Bedarf.

**Offene Freigabepunkte:** Keine harte RSS- oder Heap-Grenze. Neben den
Transportpuffern existieren Chunkkopien, geprüfte Seiten, Metadaten, Level,
Zeichenketten und verschachtelte JS-Objekte gleichzeitig. Referenzierte Bytes
sind kein Maß für die Größe zusammengesetzter Arrays, Maps und Objekte.
Der Guard prüft Zstd-Rahmen und Blockgrenzen; die interne Entropiedekodierung,
Rückverweise, temporäre Allokationen und Laufzeit von fzstd sowie Hyparquets
Objektaufbau bleiben vom geprüften Fremdcode abhängig. Ein Worker-Abbruch
erzwingt keine RAM-Quote. Vor Aktivierung: feste Versionen, Lizenz- und
Quellprüfung, Browser-Paketierung, reale Seitenkompatibilität und
Spitzenverbrauch im Zielprozess einschließlich Abbruch unter Last prüfen.

## Auswahl, Lesegrenzen und Fehler

Die Auswahl nutzt die einschließende sphärische Rechteckgrenze mit einem
Meter Reserve. Berührungen, Datumsgrenze, Pole und überlappende Partitionen
werden berücksichtigt. Erst wenn **alle** ausgewählten Footer geprüft sind,
liefert `openRegion({lat, lon, radiusKm, signal})` alle Gruppen der gewählten
Dateien als `{blocks, readBlock}`. Nur ein vollständig disjunkter Katalog
ohne `pinnedIds` ergibt `null`. Der Suchkern prüft auch nach 30 Treffern
alle weiteren Blöcke, deren Entfernungsuntergrenze den Radius nicht übersteigt.
Der Abstand des 30. Treffers begrenzt nur die Rangliste. Weiter entfernte
Treffer im Radius können Dubletten verknüpfen oder Kontaktangaben widersprechen.

Unterstütztes Profil: GeoParquet-WKB-Punkte mit Standard-CRS, explizitem
`bbox`-Covering, exakten nichtleeren Koordinatenstatistiken ohne Nullwerte,
geordneten, nicht überlappenden internen Chunks und ZSTD für `id`, `bbox`,
`taxonomy`, `operating_status`, `addresses`, `phones`, `names`. Neue oder
abweichende Schemata können abgelehnt werden. Metadatenprüfung umfasst
Spaltenpfade und Typen, Zeilenzahlen, Dictionary-/Datenoffsets, Dateigrenzen,
Größen und räumliche Einschließung. Der Leser fasst benachbarte projizierte
Chunks bei höchstens 8 KiB Lücke bis 2 MiB zusammen. Die Lücken zählen mit.
Jeder Aufruf von `file.slice` muss vollständig in einem dieser Lesebereiche
liegen. Ihre ursprüngliche Gesamtlänge begrenzt auch die Summe der Kopien.

Für den Transport kann der Leser mehrere Lesebereiche derselben Gruppe
in einem Abruf von höchstens 2 MiB zusammenfassen. Dazu betrachtet er die
Lücken je Gruppe in aufsteigender Größe bis einschließlich 48 KiB. Die
zusätzlich übertragenen Bytes dürfen zusammen höchstens 10 % der komprimierten
projizierten Chunkgrößen dieser Gruppe ausmachen. Die Gruppengrenze von
8 MiB gilt einschließlich aller Lücken. Zusätzliche Lücken bleiben für
`file.slice` gesperrt, auch bei einer Abfrage über beide Ränder hinweg.

Nach den Footern reserviert der Leser rechnerisch die ursprünglichen Bytes
aller Gruppen, deren Rechteck die umschließende Suchfläche berührt. Nur der
Rest des Leser- und Anbieterbudgets steht für zusätzliche Lücken zur Verfügung.
Die genauere Entfernungsauswahl des Anbieters kann weniger Gruppen benötigen;
in diesem Fall plant der Leser vorsichtig und bündelt gegebenenfalls weniger.
`block.bytes` und `maxBytes` enthalten die tatsächlich geplanten Transportbytes.
Jeder Abruf belastet das Bytebudget mit der gesamten angeforderten Länge.

| Grenze | Maximum |
|---|---:|
| Footer einschließlich Abschluss | 4 MiB je Datei |
| Zeilen / reservierte Daten / entpackte Spalten je Gruppe | 100.000 / 8 MiB / 12 MiB |
| Bereiche je Gruppe / Werte je projiziertem Chunk | 32 / 2 Millionen |
| `files` / `requests` je Suche | 4 / 1.024 |
| `blocks` / `rows` je Suche | 160 / 4 Millionen |
| `bytes` einschließlich Footer / `expanded` für Datengruppen | 192 MiB / 512 MiB |

`limits` kann nur die sechs benannten Suchgrenzen senken. Ein Block darf
pro Region genau einmal mit passender ID, Zeilenzahl, Bytebudget und
demselben Signal abgerufen werden. Der Leser arbeitet seriell. Fehlende
Zeilen, Projektionsfelder oder Koordinaten, Widersprüche zum Index,
Budgetfehler, abgelehnte Bereiche und Decoderfehler brechen die Suche ab.
Es wird keine Teilliste zurückgegeben. Abbruch ergibt `AbortError`;
Transportfehler werden weitergereicht.

## Nachweise

```sh
node port-adapters/tests/place-reader.cjs
node port-adapters/tests/place-provider.cjs
```

Die synthetische Leserprobe benötigt Node 22 mit `node:zlib`-Zstd-Unterstützung.
Sie prüft echte Zstd-Frames mit null und einem Byte Ausgabe, falsche
Größenangaben und ein erschöpftes Seitenbudget. Sie durchläuft den Suchkern
mit zwei angrenzenden Dateien,
einem simulierten Transport und Decoder. Sie prüft unter anderem ungültige
Metadaten, Abbruch, falsche Bereichsantworten, Dekompressionsgrenzen und
einen Fehler nach dem ersten erfolgreich dekodierten Block.

Ein synthetischer Vergleich mit 46 Gruppen liest dieselben Zeilen einmal
mit genau dem ursprünglichen Bytebudget und einmal mit Platz für Lücken.
Einschließlich Footer sinkt die Zahl der Abrufe von 278 auf 140, während
die übertragene Menge von 13.800.012 auf 15.111.012 Bytes steigt. Die Probe
vergleicht Treffer und dekodierte Gruppen. Sie misst keine Netzlaufzeit.

Eine zweite Leserprobe füllt die Rangliste mit 30 Treffern. Im nächsten,
weiter entfernten Block steht für dieselbe ID eine andere Telefonnummer.
Der Leser muss auch diesen Block liefern, damit der Anbieter die strittige
Nummer unterdrücken kann. Reicht das Abrufbudget dafür nicht, scheitert
die gesamte Suche mit `BUDGET` statt eine ungeprüfte Liste auszugeben.
Tests des festen Decoders mit Hyparquet und fzstd gehören zum späteren Anschluss.

## Frühere Offline-Stichproben (hier nicht wiederholt)

Offline-Stichprobe mit einem privaten Katalog aus 16 Items und
den lokal vorhandenen Footern der Partitionen `00010` und `00011`:
Bei 51,47352° N, 14° E und 10 km Radius wurden beide Dateien ausgewählt.
Vier simulierte Bereichsantworten aus lokalen Bytes lieferten insgesamt
6.331.990 Bytes. Der lokale Hyparquet-Metadatenparser lieferte 1.024 Gruppen
mit 12.364.374 Zeilen. Für jede Gruppe stimmte die reservierte Bytezahl mit
der Summe aus Hyparquets `parquetPlan` für die sieben Spalten überein
(Maximum 1.768.704 Bytes). Die Footer wurden dabei gegen die lokalen Dateien
verglichen. Die Probe belegt weder die Herkunft der Dateien noch die
Dekodierung echter komprimierter Zeilen.

Separate begrenzte Datenprobe: Für Gruppe `445` in Partition `00010`
des Overture-Releases `2026-12-16.0` wurden sechs geprüfte Bytebereiche
(1.120.967 Bytes) mit lokal geprüftem Footer, Hyparquet und Node-22-Zstd
im Speicher verarbeitet. Der Reader lieferte alle 16.304 Zeilen.
Von 50 dekodierten Seiten waren neun leer. Es wurden nur Zähler
protokolliert. Nativer Transport einschließlich ETag-Prüfung, Worker-Isolation
und die Abnahme der gesamten Suche bleiben separat zu prüfen.
