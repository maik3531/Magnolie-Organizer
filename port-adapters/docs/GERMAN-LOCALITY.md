# Lokaler Suchmittelpunkt für Deutschland

`port-adapters/german-locality.js` wird später als Funktionsquelle in den
Anbieter eingebunden. Der Adapter registriert keinen Anbieter und benötigt
weder Module noch DOM, Buch, Speicher oder Netzwerk.

```js
const resolve = portGermanLocalityResolver(deTsv); // einmal je Datenstand
const result = resolve(auftrag.ort, standardOrt);
```

`deTsv` ist der bereits entpackte und als UTF-8 dekodierte Inhalt von
`DE.txt`. Beide Ortsargumente sind Strings: fünfstellige PLZ, Ortsname
oder `PLZ Ort`. Nur `""` im ersten Argument erlaubt die Verwendung des
separat bereitgestellten `standardOrt` (Vorgabe `""`). Der Aufrufer muss
explizite Eingaben unverfälscht weitergeben und darf fehlerhafte Eingaben
nicht durch `""` ersetzen. Niemals den Suchbegriff, Absendertext oder eine
komplette Anschrift übergeben. Der Adapter extrahiert daraus keinen Ort.

Nur `status: "ok"` liefert einen Suchmittelpunkt:

```js
// resolve("Koeln") mit dem unten genannten Datenstand, gerundet
({ status: "ok", source: "input", name: "Köln", postalCode: null,
   lat: 50.9404, lon: 6.9608, approximate: true,
   basis: "postal_mean", postalCodeCount: 45 })
```

`source` ist `input` oder `fallback`. Auch eine einzelne PLZ liefert nur
einen Schätzwert (`basis: "postal_code"`, `postalCode` als String).
Bei mehreren PLZ desselben Namens und Verwaltungsbereichs ist das Ergebnis
das ungewichtete Mittel der WGS84-Koordinaten je PLZ. Als ungefähres Zentrum
anzeigen. Die Daten liefern weder eine exakte Position noch einen Nachweis
für Zustellbarkeit oder einen Großempfänger.

Bei `missing` (beide leer), `invalid` (Format oder Länge), `not_found`
(kein passender Datensatz) oder `ambiguous` (mehrdeutig) die Suche anhalten
und um Präzisierung bitten. Kein zweiter Versuch mit dem Standardort.

## Auswahl und Grenzen

- Maximal 200 UTF-16-Codeeinheiten je abgefragtem Ort. NFC, vereinheitlichte
  Leerzeichen, Kleinschreibung und ä/ae, ö/oe, ü/ue, ß/ss für den Vergleich.
  Keine unscharfe Auswahl. Mehrere längere Namen mit demselben ersten
  Wort bzw. Wortanfang bis zur Leerzeichengrenze melden bei fehlendem
  exaktem Treffer Mehrdeutigkeit. Ein einzelner längerer Name reicht nie.
- Nur übereinstimmende bereinigte Originalnamen und alle drei Verwaltungscodes
  dürfen zusammenfallen. Gleiche PLZ mit widersprüchlichen Punkten bleiben
  mehrdeutig. Identische Zeilen zählen einmal. Die Codes reichen teils nur
  bis zum Landkreis; gleichnamige Orte darin sind so nicht sicher trennbar.
- Höchstens 8 Mi UTF-16-Codeeinheiten und 50.000 Zeilen, sonst `RangeError`;
  falscher Datentyp: `TypeError`. Ungeeignete Zeilen werden übersprungen.
  Erwartet werden höchstens 1.024 Zeichen je Zeile, zwölf TSV-Felder,
  DE, fünfstellige PLZ, Ortsname, Verwaltungscodes im geprüften DE-Format,
  Dezimalkoordinaten innerhalb 47,2–55,1° N und 5,8–15,1° E sowie `accuracy`
  1, 4 oder 6. Das Rechteck ist eine Plausibilitätsprüfung. Ein leerer
  oder unvollständiger Index erlaubt keine Aussagen über fehlende Orte.

## Quelle und Prüfung

Quelle: [GeoNames](https://www.geonames.org/), [DE.zip](https://download.geonames.org/export/zip/DE.zip),
[Format](https://download.geonames.org/export/zip/readme.txt), Lizenz
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Bearbeitung: Auswahl und Prüfung der DE-Zeilen, Normalisierung, Indexierung,
Entfernung von Duplikaten und Berechnung angenäherter Mittelpunkte.
Bei späterer Auslieferung die Quellen-, Lizenz- und Änderungshinweise
mitführen. Das Repository enthält hier keine GeoNames-Datendatei.

Manuelle lokale Stichprobe (DE.txt vom 20.12.2026, 23.296 Zeilen,
davon 8.242 ohne `accuracy`), mit `02625` als verfügbarem Standardort:

| Eingabe | Ergebnis |
|---|---|
| `02625` | Bautzen, 51.1825 / 14.4292 |
| `02619` | `not_found` – Agentur für Arbeit Bautzen ohne `accuracy` |
| `02627`, `Tettau`, `Frankfurt` | jeweils `ambiguous` |
| `01945 Tettau`, `96355 Tettau` | getrennt aufgelöst, 51.4333 / 13.7333 und 50.4698 / 11.2589 |
| `Koeln`, `Görlitz` | angenäherte Zentren aus 45 bzw. 3 PLZ, 50.9404 / 6.9608 und 51.1560 / 14.9685 |
| `Frankfurt am Main`, `Frankfurt (Oder)` | getrennte Zentren aus 41 bzw. 4 PLZ |

Synthetische Prüfung aus der Projektwurzel mit Node 22:
`node port-adapters/tests/german-locality.cjs`. Sie prüft beide
Zeilenreihenfolgen, Namensvarianten, Mehrdeutigkeit, Fallback, Duplikate,
ungültige Zeilen, Koordinaten und Eingabegrenzen ohne lokale Datendatei.
