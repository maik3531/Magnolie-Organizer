# Lokaler Suchkern für Overture Places

`port-adapters/place-provider.js` ist eine gemeinsame JS-Funktionsquelle für
die spätere Bündelung. Sie stellt `search` und `hasDefaultPlace` bereit.
Sie registriert kein `window.MagnoliePlaces`, ermittelt keinen Standort und
enthält weder einen Netz- noch einen Parquet-Client.

## Einbindung und echte Datenprobe

Für einen partitionsabhängigen Index kann anstelle von `blocks` und
`readBlock` eine externe Funktion `openRegion` übergeben werden. Sie liefert
`{ blocks, readBlock }` oder `null`, wenn der vollständige Katalog keine
überlappende Datei enthält. Der Kern ruft sie erst
nach erfolgreicher Auftrags- und Ortsprüfung mit dem tatsächlichen Mittelpunkt,
Radius und Abbruchsignal auf. `maxBlockBytes` übergibt zusätzlich das
Gesamtbudget des Anbieters für alle Datenblöcke, damit der Leser bei knappen
Grenzen auf zusätzliche Transportbytes verzichten kann. Der Anbieter prüft
die gemeldeten Blockgrößen weiterhin selbst. Beide Betriebsarten schließen sich aus.

Beide Funktionsquellen in denselben Gültigkeitsbereich einbinden. Der Aufrufer
stellt die dekodierte DE-Tabelle, den vollständigen Blockindex eines festen
Datenstands und einen begrenzten Leser bereit:

```js
const provider = portPlaceProvider({
  resolve: portGermanLocalityResolver(deTsv),
  standardOrt: "", // nur separat geprüfte Ortsangabe, optional
  blocks,          // [{ id: "part10:445", bbox: [west, south, east, north], rows, bytes }, ...]
  async readBlock(id, { signal, rows, maxBytes }) {
    // Beispiel: vertrauenswürdiger lokaler Leser, vom Aufrufer bereitzustellen.
    return reader.readGroup(id, { signal, rows, maxBytes,
      columns: ["id", "bbox", "taxonomy", "operating_status", "names", "addresses", "phones", "websites", "emails"] });
  }
});
const controller = new AbortController();
const results = await provider.search({
  kategorie: "augenarzt", suchbegriff: "Augenarzt Thomas",
  ort: "02625 Bautzen", ortExplizit: true, erweitert: true, radiusKm: 10
}, { signal: controller.signal });
```

Für die nächste Probe mit echten Daten:

1. Für jede relevante Datei und Zeilengruppe des **gleichen** Overture-Releases
   eine eindeutige String-ID vergeben. Die Reihenfolge im Index bestimmt die
   Reihenfolge gleich weit entfernter Treffer. `bbox` in WGS84 aus
   `min(xmin), min(ymin), max(xmax), max(ymax)` nach außen sicher begrenzen.
   Rechtecke dürfen den Antimeridian nicht überqueren; im Zweifel ein größeres
   einschließendes Rechteck verwenden. Fehlende Metadaten oder unvollständige
   Abdeckung beim Aufbau des Index melden. Der Kern kann ausgelassene Gruppen
   und falsche Grenzen ungelesener Blöcke nicht erkennen.
2. `rows` ist die exakte Zeilenzahl, `bytes` eine positive ganzzahlige
   Obergrenze für den Leseaufwand der Projektion einschließlich nötiger
   Zusatzdaten. Der Leser muss diese Grenze **vor** jedem Zugriff, eigene
   Dekompressions- und Zeitgrenzen sowie `signal` durchsetzen. Der Kern
   reserviert die volle Obergrenze vor jedem Aufruf; er kann tatsächliche
   Bytes hinter dem Leser nicht messen. Nur ID und Leseoptionen erreichen
   den Leser. Keine Suchtexte, Ortsangaben oder Koordinaten übergeben.
3. Ein vollständiges dichtes Array in physischer Reihenfolge zurückgeben.
   Keine Vorfilterung, Kürzung oder Platzhalter für Lese-/Dekodierfehler.
   Fehler als Ablehnung weitergeben. `OFFLINE` nur bei bestätigtem Netzausfall.
   Pro Suche sind höchstens 160 gelesene Blöcke, 4 Millionen Zeilen und
   192 MiB reservierte Lesemenge sowie insgesamt 16.384 unterschiedliche
   Dublettenschlüssel erlaubt. `limits: { blocks, rows, bytes, keys }`
   kann einzelne Grenzen senken. Maximal 50.000 Indexeinträge und 100.000
   Zeilen je gelesenem Block. Dies sind Schutzgrenzen, keine Messwerte.
4. Zur Abnahme in einer vollständig abgedeckten Region dieselben Suchaufträge
   mit engem Index und mit Welt-Rechtecken ausführen (bei ausreichendem Budget).
   Reihenfolge, Entfernungen und Details vergleichen. Aufrufe und reservierte
   Bytes zählen. Für Bautzen unter anderem Tierarzt, Hausarzt, Augenarzt,
   Arbeitsamt und Museum prüfen. Fehlende Angaben sowie falsche Klassifikationen
   getrennt protokollieren. Echte Overture-Daten wurden hier nicht ausgeführt.

## Semantik

- [Ortsauflösung](GERMAN-LOCALITY.md): Nur der geprüfte Standardort ergibt
  `hasDefaultPlace: true`. Bei geändertem Standardort die Instanz vor der
  nächsten Freigabe neu erstellen. Für diesen Anbieter den Parser als
  `ortsSuchauftrag(eingabe)` **ohne** Standardort aufrufen und den Standardort
  nur dem Anbieter übergeben. So bleibt eine fehlende Ortsangabe von einer
  ausdrücklich eingegebenen unterscheidbar. `ortExplizit` muss mit einem nichtleeren
  `ort` übereinstimmen. Einmalige `position: { lat, lon }` nur bei erweiterter
  Suche mit leerem Ort, als endliche Zahlen in ±90°/±180°. Die Oberfläche
  verbraucht die Freigabe, der Kern speichert die Position nicht. Ohne beide
  Angaben wird nur der bestätigte Standardort verwendet. Kein Absendertext.
- Radius ohne Erweiterung 10 km, sonst 1/5/10/25/50/100 km. Der Kern sortiert
  nach dem sphärischen Mindestabstand zum Blockrechteck mit 1 m Sicherheitsabzug.
  Er berücksichtigt den nächsten Längengrad einschließlich Datumsgrenze und
  das mögliche innere Maximum des Skalarprodukts. Trefferentfernung per
  Haversine mit Erdradius 6.371.000 m, ohne Rundung. Der Radius ist inklusiv.
  Nur Blöcke mit einer Untergrenze oberhalb des Radius entfallen. Auch nach
  30 Treffern prüft der Kern alle übrigen Blöcke: Weiter entfernte passende
  Zeilen im Radius können IDs verknüpfen oder Kontaktangaben widersprechen.
  Der 30. Abstand begrenzt daher nur die Rangliste. Reicht das Lesebudget
  nicht für die vollständige Prüfung, endet die Suche mit `BUDGET`.
  Gleichstand entscheidet die ursprüngliche Block- und Zeilenreihenfolge.
- Projektion nach dem lokal geprüften Schema der Referenz für Overture
  `theme=places/type=place`, Stand 2026-12-16.0. Punkt aus der Mitte von
  `bbox.{xmin,ymin,xmax,ymax}`; höchstens 0,0001° Spannweite je Achse für
  Rundungsdifferenzen. Ungültige oder fehlende Punkte entfallen. Zulässiger
  `operating_status`: `open`, `operating`, `unknown` oder fehlend/null.
  Geschlossene Einträge entfallen. Keine Aussage über heutige Öffnungszeiten.
- `taxonomy.primary` wird anhand einer Positivliste geprüft. `arzt` umfasst
  ausgewählte humanmedizinische Kategorien, `hausarzt` nur Allgemein- und
  Familienmedizin. Zahn- und Tiermedizin werden separat behandelt.
  Für Behörden ist eine passende Bezeichnung am Anfang von `names.primary`
  erforderlich. `employment_agency` allein belegt keine Behörde. Ein
  Namensabgleich ist kein amtlicher Echtheitsnachweis. Die Listen sind
  bewusst konservativ und können falsch kategorisierte Orte auslassen.
- Nur der erkannte Kategorieanfang entfällt beim Namensvergleich. Alle
  übrigen Wörter müssen im Namen vorkommen, unabhängig von der Reihenfolge
  (NFC, Kleinschreibung, ae/oe/ue/ss). Ein `Köln` in `Augenarzt Thomas Köln`
  bleibt Namensbestandteil. Keine erneute Ortszerlegung. Suchtext bis 300,
  Ort bis 200 UTF-16-Codeeinheiten.
- Doppelte IDs oder gleicher normalisierter Name mit gleicher DE-PLZ und
  nummerierter Straße zählen einmal. Sonst werden Name (ersatzweise ID),
  Punkt, Telefon und Teiladresse gemeinsam verglichen. Es bleibt der nähere
  Datensatz, bei Gleichstand der frühere. Keine Zusammenführung von Details.
  Pro Treffer bleiben auch bei einem Wechsel des Datensatzes alle erkannten
  IDs und Vergleichsschlüssel erhalten (zusammen höchstens 64, sonst `BUDGET`).
  Auch für Gruppen außerhalb der ersten 30 zählen die Schlüssel zum Gesamtlimit.
  Für diese Gruppen speichert der Kern nur die Zuordnung der längenbegrenzten
  Schlüssel, ihre Anzahl und die noch übereinstimmenden Kontaktwerte. Eine
  spätere Zeile kann die Gruppe wieder in die Rangliste bringen.
  Bei abweichendem oder fehlendem Telefon, Website- oder E-Mail-Wert entfällt
  das jeweilige Feld dauerhaft für diesen Treffer.
  Die Heuristik garantiert keine Identität realer Einrichtungen.
- `addresses[]` mit `country: "DE"` liefert aus `freeform`, `postcode`,
  `locality` nur `besucheranschrift`. Für Behörden entfallen `telefon`, `website` und `email`
  vollständig. Das gilt bei einer Behördenanfrage und unabhängig vom Suchmodus
  bei öffentlicher Taxonomie oder einer erkannten Amtsbezeichnung im Namen.
  So bleibt auch bei Freitext die Besucheranschrift für Karte und Route nutzbar.
  Eine passende Adresse, eine Website oder Bestätigungsfelder der Overture-Zeile
  belegen die Rufnummer nicht. Eine spätere Anrufaktion setzt eine separate,
  ausdrücklich verifizierte Amtsquelle und eindeutige Zuordnung zur Dienststelle
  voraus. Der Suchkern bindet derzeit keine solche Quelle ein.
- Nur Listen mit genau einem Eintrag in `websites` bzw. `emails` können
  das jeweilige Feld liefern. Widersprechen sich erkannte Dubletten, entfällt
  das betroffene Feld. Ungültige Kontaktwerte lassen den übrigen Treffer intakt.
  Die Provider-Probe prüft Normalisierung, ungültige und mehrdeutige Ziele,
  Behörden und Dubletten synthetisch. Sie prüft keine Übereinstimmung mit
  Worker- oder Oberflächenfiltern.
- Bei anderen Treffern ergibt `phones[]` höchstens eine
  normalisierte deutsche Nummer. Bei mehreren unterschiedlichen Kandidaten
  oder mehr als 16 Einträgen entfällt das jeweilige Detail. Auch Teiltreffer
  ohne Adresse oder Telefon bleiben erhalten. Keine abgeleiteten Postziele,
  Öffnungszeiten, Anbieter-IDs oder Rohobjekte im Ergebnis.

## Fehler und synthetische Prüfung

`[]` bedeutet eine abgeschlossene Suche ohne Treffer. Fehler brechen die
gesamte Suche ab: `QUERY`, `INVALID_POSITION`, `MISSING_PLACE`, `INVALID_PLACE`,
`AMBIGUOUS_PLACE` vor dem ersten Lesen; `INDEX`/`LIMIT` bei ungültigen
Metadaten oder Grenzen, `BUDGET` bei Überschreitung, `INCOMPLETE` bei falscher
Blocklänge oder Lücken und `CONFLICT` bei widersprüchlicher Mehrfachzuordnung
auch außerhalb der ersten 30 Treffer. Abbruch ergibt `AbortError`. Leserfehler werden
weitergereicht. Keine Teilliste bei Abbruch oder Fehler.

```sh
node port-adapters/tests/place-provider.cjs
node port-adapters/tests/german-locality.cjs
node magnolie-organizer/pruefungen/orts-suchauftrag.mjs
```

Die Node-22-Probe nutzt den echten Ortsauflöser mit synthetischen TSV-Zeilen,
den vorhandenen Parser und synthetische Overture-Zeilen. Zwölf Vergleiche
gegen eine unabhängige Vollsuche über Sehnenlängen prüfen die räumliche
Auswahl. Weitere Fälle decken die Datumsgrenze, alle Radien, Gleichstände,
Duplikate, Kategorien, Teiltreffer, Abbruch und Budgetfehler ab.
