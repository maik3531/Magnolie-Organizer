# Ortssuche im eigenen Worker

`place-worker.mjs` trennt den vertrauenswürdigen Host von der synchronen
Dekodierung. Die Ortsauflösung, Auswahl der Dateien und Auswertung der
Treffer übernehmen [Resolver](GERMAN-LOCALITY.md), [Leser](PLACE-READER.md)
und [Provider](PLACE-PROVIDER.md). Es gibt keine Registrierung an der
Oberfläche, keine eigene Netzimplementierung und kein mitgeliefertes Codec-Bündel.

## Einbindung durch den Host

```js
const host = portPlaceWorkerHost({
  createWorker, catalog, table, standardOrt: "", transport, verifyFooter,
  timeoutMs: 30000, limits: { requests: 128, bytes: 32 * 1024 * 1024 }
});
const rows = await host.search(auftrag, { signal: controller.signal });
```

`createWorker()` erhält keine Argumente. Der Host legt den lokalen,
geprüften Einstiegspunkt und alle Abhängigkeiten vorab fest. Jeder Aufruf
muss einen neuen dedizierten Worker liefern. Im festen Worker-Einstieg
werden die drei Funktionen und die geprüften Module statisch eingebunden.
Der [Decoder mit Seitenprüfung](PLACE-READER.md#fester-worker-decoder)
setzt lokal bereitgestellte Module für Hyparquet und fzstd voraus:

```js
import { portPlaceDecoder } from "./place-decoder.mjs";
// hyparquet und fzstd: statische Modulimporte des geprüften Worker-Bündels
const decoder = portPlaceDecoder({ hyparquet, fzstd });
portPlaceWorker(port, {
  portGermanLocalityResolver, portPlaceReader, portPlaceProvider, decoder
});
```

`port` ist `self` im WebWorker oder `parentPort` in Node. Für die spätere
Web-Auslieferung müssen die Funktionsquellen und der Einstieg lokal fest
gebündelt werden. Die drei JS-Dateien unterstützen zusätzlich CommonJS für
statische Imports im Node-Test. Keine Auswertung von Quelltext, keine
Skriptpfade, Decoder oder Funktionen in den Auftragsdaten. Der Worker erhält
keine native Brücke. Der Host muss die Isolation, CSP und Beschränkung von
Netz- und Dateizugriff unabhängig vom Nachrichtenprotokoll sicherstellen.

`catalog` ist die vollständige native Katalogprojektion mit verpflichtenden
`pinnedIds` (bis 64 Partitionen). Der Host kopiert sie bei der Erstellung.
`table` ist der geprüfte deutsche GeoNames-Text (bis 8 Mi Zeichen),
`standardOrt` optional nur die Ortsangabe. Keine Buchdaten übergeben.
Für Textorte und Standardorte ist `table` Pflicht. Ohne Tabelle lehnt der Host
einen konfigurierten Standardort bei der Einrichtung und eine Textsuche vor
dem Workerstart ab. Nur für eine explizite `position` bei leerem `standardOrt`
entfällt die Tabelle in der Worker-Nachricht, selbst wenn der Host eine besitzt.
Host und Worker prüfen `erweitert: true`, den zugelassenen Radius,
`ort: ""`, `ortExplizit: false` und endliche Koordinaten innerhalb ±90°/±180°.
Der Worker erzeugt dann keinen GeoNames-Resolver. Jede unerwartete
Ortsauflösung bricht ab. Die Prüfung von Abdeckung, Bereichen, Budget und
Footer bleibt für beide Wege identisch. `search` verwendet die
Auftragsfelder des Providers und liefert eine vollständige Liste mit bis
zu 30 Treffern. Der Host prüft die optionalen Zeichenketten `website` und
`email` erneut und entfernt unzulässige Ziele einzeln. Bei erkannten
Behörden entfallen beide sowie `telefon`. Der native Transport bleibt unverändert.
Der Worker-Host veröffentlicht kein synchrones `hasDefaultPlace`.
Der [Client](../place-client.mjs) prüft die Syntax der Absenderzeile vorab und setzt
`standardOrt` nur bei leerem `query.ort` ohne Einmalposition. Erst der Resolver im Worker
bestätigt die Zuordnung vor `openRegion`; sonst folgt `MISSING_PLACE`.
Ein Host ist für einen Datenstand und eine Freigabe bestimmt. Bei Widerruf
`host.stop()` aufrufen und die Instanz verwerfen.

## Client für das Anwendungsfenster

Der Import von `place-client.mjs` installiert nichts. Ein vertrauenswürdiger
Einstieg kann `portPlaceClient({ scope, send, changed, createWorker, getDefaultPlace })`
einmal für das Hauptfenster anlegen. Die Fenster- und Paketintegration erfolgt
separat. Das Fenster muss `send` an seinen eigenen nativen Kanal binden und
bei einem Profilwechsel `reset()` aufrufen. Erst nach `unlock()` und einer
neuen nativen `ready`-Nachricht erscheint `scope.MagnoliePlaces`.
`dispose()` entfernt den Client endgültig.

Der Client liest die gerätelokale Entscheidung über `preferences.read()`.
Nur eine bewusste Aktivierung verwendet `enable(revision)`. Ein Wechsel des
Umkreises verwendet `setRadius(revision, radiusKm)`, keine erneute Freigabe.
`revoke()` hat Vorrang vor laufenden Anfragen. Die Rückkehr der Verbindung
ermöglicht neue Aufträge, löst aber weder eine Suche noch eine Ortung aus.

Der Kanal behandelt `range` und `ranges` als jeweils einen Auftrag mit
fortlaufender Sequenznummer. Bei `ranges` enthält die erste Antwort für
jeden Bereich genau `Content-Length` und `Content-Range`. Die Nutzdaten
folgen in Auftragsreihenfolge in Blöcken von höchstens 192 KiB. Ein Block
kann mehrere Bereiche berühren. Erst nach Prüfung von Auftrag, Index,
Länge, Kodierung und Quittungskennung folgt das zugehörige `ack`. Der
Client wartet höchstens fünf Sekunden auf den nächsten Block und gibt
erst nach dem letzten Block die vollständige Paketliste an den Host.

## Ablauf und Grenzen

- Pro Host läuft höchstens eine Suche (`BUSY`). `stop()` bricht den
  laufenden Auftrag ab. Erst nach Abschluss des Promise erneut starten.
  Ein verpflichtendes `AbortSignal`, `stop()` oder spätestens 60 Sekunden
  begrenzen die Laufzeit. Abbruch ergibt `AbortError`, Zeitablauf
  `TimeoutError`. Fehler enthalten feste Codes ohne Nutzdaten.
- Nur der private Kanal dieses Workers wird bedient. Der Host verlangt
  fortlaufende Sequenznummern und genau eine ausstehende Operation.
  `transport({release, id, start, end, signal})` erhält ausschließlich
  gepinnte, begrenzte Bereiche `[start,end)`. Pro Suche höchstens vier
  Dateien, 256 Abrufe und 64 MiB Bereichsdaten, je Abruf höchstens 4 MiB.
  `limits.files`, `limits.requests` und `limits.bytes` können diese Grenzen
  senken. Für den nativen Gesamthaushalt einschließlich GeoNames bleibt
  der Host verantwortlich.
- Optional erhalten Reader und Workerhost `transportRanges({release, id, ranges, signal})`.
  Der Reader schickt je Zeilengruppe zwei bis vier aufsteigende, disjunkte
  `[start,end)`-Paare einer verifizierten Datei (je höchstens 2 MiB, zusammen
  höchstens 8 MiB). Jedes Paar zählt als Abruf. Erwartet wird je Paar genau
  ein 206-Paket in derselben Reihenfolge. Ohne diesen Transport, bei
  Einzelresten und für beide Footer-Teile bleibt es bei `transport`.
  Nach einem Fehler endet die Suche ohne erneuten Einzelabruf.
  Die bisherigen `slice`-Rechte bleiben unverändert.
- Für jede Datei sind zuerst die letzten acht Bytes, dann exakt der
  angekündigte Metadatenbereich zulässig. Der Host vergleicht den vom
  Leser zusammengesetzten Footer byteweise mit beiden Antworten. Nur
  `verifyFooter({release, id, footer, signal}) === true` nach dem Abwarten
  der nativen Prüfung gibt die Dekodierung und Datenbereiche vor dem
  Footer frei. Für URL, Versionsbindung, SHA-256, HTTP-Prüfungen und
  Empfangsgrenzen gelten die [Transportvorgaben](PLACE-READER.md).
  Die räumliche Abdeckung und die zulässigen Spalten prüft der feste Leser.
- Bei jedem Abschluss wird der Kanal geschlossen und der Worker beendet.
  Der Host widerruft das eigene Signal der nativen Operationen; deren
  Implementierungen müssen es unmittelbar beachten. Späte Antworten
  werden verworfen. Ein blockierter Host kann seinen Timer nicht bedienen:
  native Aufrufe müssen asynchron bleiben und eigene Fristen erzwingen.
  Die Budgets begrenzen Datenmengen und Arbeit. Sie garantieren keine
  feste RAM-Obergrenze für WebWorker oder Speicher beim strukturierten Kopieren.

## Lokale Prüfung

Mit Node 22 aus der Projektwurzel:

```sh
node port-adapters/tests/place-worker.mjs
node port-adapters/tests/place-client.mjs
node port-adapters/tests/place-contact.cjs
node port-adapters/tests/place-reader.cjs
node port-adapters/tests/place-provider.cjs
node port-adapters/tests/german-locality.cjs
```

Der Worker-Test verwendet echte `node:worker_threads` und ausschließlich
synthetische Tabellen, Bereichsantworten und Decoder. Er prüft unter anderem
einen synchron blockierten Decoder, einen Fehler nach dem ersten Treffer,
ungültige Nachrichten, veränderte Footer und verspätete native Antworten.
Die Testdatei `place-worker-entry.mjs` enthält absichtlich fehlerhafte
Gegenstellen und ist ausschließlich für diesen Test bestimmt.
