# #791 – Tablet-Systemimport: doppelte JSON-Tiefenkopie vermeiden (07.12.2026)

Basis main e002438e3594f0102c76f7ca9370ab6602b55584, v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, gleicher Produktblob 3329b4727554fd31ce7fd715e28e77aa0090ecf6 auch im historischen geprüften Head 7a7d90b04796cf338b98f0fdbb87e8da1c967043. #795 gemergt, #799/#800/#807 geschlossen; vorhandene Herkunftsserie nicht erneut anwenden. Eigene Teilreservierung: https://github.com/maik3531/Magnolie-Organizer/issues/791#issuecomment-7475838623. Kein weiterer aktiver Vermerk im gelesenen Thread, keine offenen PRs bei Beginn.

Das vollständige JS-Modul kopiert bei Aufbau von proposed den gesamten Buchinhalt und danach die ausgewählte Sammlung sowie Jahrestage erneut. Die Kopie enthält beide Sammlungen bereits. Der Kandidat nutzt genau diese getrennten Kopien, hängt die neuen normalisierten Zeilen an und lässt die nachfolgenden Normalisierungs-, Wiederöffnungs-, Identitäts-, Größen- und Speicherbedingungen unverändert. Zwei JSON-Deserialisierungen weniger, keine zusätzliche Berechtigung. Der Quellvergleich vorwärts/rückwärts ergibt exakt den Originaltext. Keine Änderung der nativen Reader oder der Produkt-main.

## Tatsächlich ausgeführte V8-Vergleichsprobe

Vollständiges Originalmodul und Kandidat, instrumentierter JSON.parse (UTF-8-Länge der deserialisierten JSON-Texte für gültige Unicode-Fixtures über encodeURIComponent), kontrollierte Doubles für Normalisierung, Zeitzonenprojektion und leeres Buch. Pläne und Fehlercode exakt gleich, Originalbuch nicht mutiert, gleiche Normalisierungs-/Projektionsaufrufe; frühe Abweisungen unverändert. Ergebniszahlen sind keine RAM-Spitzen- oder Gesamtlaufzeitmessung. Node-Verpackung des tatsächlich ausgeführten Probenkörpers beigefügt; keine zusätzliche Node-Ausführung.

```json
[
  {
    "case": "neuer Kontakt",
    "result": "ok",
    "bytesBefore": 2192,
    "bytesAfter": 2188,
    "clonesBefore": 10,
    "clonesAfter": 8,
    "normalizations": 4
  },
  {
    "case": "bekannte Identitaet, neue RowBinding",
    "result": "ok",
    "bytesBefore": 4781,
    "bytesAfter": 4085,
    "clonesBefore": 9,
    "clonesAfter": 7,
    "normalizations": 4
  },
  {
    "case": "10000 Kontakte + 2000 Jahrestage",
    "result": "ok",
    "bytesBefore": 6763662,
    "bytesAfter": 5643430,
    "clonesBefore": 10,
    "clonesAfter": 8,
    "normalizations": 4
  },
  {
    "case": "leere Quelle",
    "result": "ok",
    "bytesBefore": 6762097,
    "bytesAfter": 5641865,
    "clonesBefore": 9,
    "clonesAfter": 7,
    "normalizations": 4
  },
  {
    "case": "Termin",
    "result": "ok",
    "bytesBefore": 2324,
    "bytesAfter": 2320,
    "clonesBefore": 8,
    "clonesAfter": 6,
    "normalizations": 4
  },
  {
    "case": "Geburtstag ableiten",
    "result": "ok",
    "bytesBefore": 2683,
    "bytesAfter": 2679,
    "clonesBefore": 10,
    "clonesAfter": 8,
    "normalizations": 4
  },
  {
    "case": "falsche Quelle",
    "result": "stale_request",
    "bytesBefore": 0,
    "bytesAfter": 0,
    "clonesBefore": 0,
    "clonesAfter": 0,
    "normalizations": 0
  },
  {
    "case": "Sync-Freigabe",
    "result": "invalid_record",
    "bytesBefore": 0,
    "bytesAfter": 0,
    "clonesBefore": 0,
    "clonesAfter": 0,
    "normalizations": 0
  },
  {
    "case": "doppelte Identitaet",
    "result": "duplicate_result",
    "bytesBefore": 187,
    "bytesAfter": 187,
    "clonesBefore": 1,
    "clonesAfter": 1,
    "normalizations": 0
  },
  {
    "case": "recycelte lokale Zeile",
    "result": "identity_conflict",
    "bytesBefore": 0,
    "bytesAfter": 0,
    "clonesBefore": 0,
    "clonesAfter": 0,
    "normalizations": 0
  },
  {
    "case": "verlorene neue Zeile",
    "result": "lossy_result",
    "bytesBefore": 224,
    "bytesAfter": 224,
    "clonesBefore": 4,
    "clonesAfter": 4,
    "normalizations": 1
  },
  {
    "case": "veraenderte Altzeile",
    "result": "existing_record_conflict",
    "bytesBefore": 6352,
    "bytesAfter": 5656,
    "clonesBefore": 10,
    "clonesAfter": 8,
    "normalizations": 4
  },
  {
    "case": "unvollstaendiger Provider",
    "result": "incomplete_result",
    "bytesBefore": 0,
    "bytesAfter": 0,
    "clonesBefore": 0,
    "clonesAfter": 0,
    "normalizations": 0
  }
]
```

13/13 Vergleichsszenarien. Im 10.000/2.000-Fall zwei doppelte JSON-Tiefenkopien entfallen; tatsächliche WebView-/Normalisierungs-/SaveACK-/Geräte-/Paketmessung ausstehend. Die vollständige JS-Integration wurde nicht ausgeführt. Historischer API34-Providerlauf #101 auf 7a7d90b0: 303 JUnit und 11 Providergruppen laut #791, nicht neu ausgeführt. AndroidSystemRecords.kt ist im aktuellen Release/main gegenüber diesem Head geändert; historische Providerabnahme nicht pauschal auf aktuelle APK übertragen. Manifest, SystemImportPolicy.kt und system-import.js sind auf den drei Pins identisch; Manifest enthält READ_CALENDAR und READ_CONTACTS, keine entsprechenden WRITE-Rechte. Zweite Kontaktquelle, unsynchronisierte lokale Serienausnahmen, Live-Widerruf, UI/SaveACK und aktuelle native Abnahme bleiben offen. Kein vollständiger Abschluss von #791.
