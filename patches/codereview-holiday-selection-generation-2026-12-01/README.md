# #860 – Laufende Kalenderabrufe bei Auswahlwechsel/Entfernen entwerten

Basis 1d0c6210edc5c003eb5df99ebc13de3369614185. Die beiden tatsächlichen Webquellen wurden über fetch_blob vollständig gelesen. Der bisherige fetch_file-Großdateiblocker ist damit für diese Quellen aufgelöst. Die GUI hält eine Momentaufnahme der Region; A→B→A akzeptiert einen alten Callback wieder. Auch nach explizitem Entfernen kann ein laufender Abruf die Daten erneut importieren. Der MCP-Abruf vergleicht nur den aktuellen serialisierten Bestand; A→B→A kann ihn identisch wiederherstellen.

Der Patch führt eine rein laufzeitgebundene Generation pro Buch (WeakMap) ein. Nur tatsächliche Änderungen an Land/Region/Alle-Regionen/Ferien und explizites Entfernen entwerten laufende GUI/MCP-Antworten. Nicht relevante Anzeigeänderungen und abgelehnte Eingaben entwerten nicht. Historische Nachweise werden nicht an die Generation gebunden und bleiben unverändert. Kein zweiter Abruf vor dem Ende des alten, kein Persistenzformatwechsel, keine Quellenaktivierung, keine Löschung zusätzlicher Daten. Die Aufnahme des künftigen expliziten Schulbereichs in denselben Schlüssel, Setup-Direktänderungen/SaveACK, vollständige Bridge-Request-ID-Korrelation und native/Port-/CI-Regressionen bleiben offen.

## Prüfnachweis
magnolie-organizer/web/anwendung.js
source Gitblob f5d2b2f0aab33f9659363007f17ce978110ccf1f
8/13 before; 13/13 after
FAIL -> PASS GUI A-B-A rejected
FAIL -> PASS GUI clear while retrieving remains cleared
PASS -> PASS GUI A-B rejected
PASS -> PASS GUI unchanged scope accepted
PASS -> PASS GUI visibility-only change accepted
PASS -> PASS invalid region rejected
PASS -> PASS GUI invalid update does not invalidate
FAIL -> PASS GUI school opt-out/in rejected
PASS -> PASS GUI replaced book rejected
FAIL -> PASS GUI fresh request succeeds after stale reply
FAIL -> PASS MCP A-B-A rejected
PASS -> PASS MCP unchanged accepted
PASS -> PASS MCP A-B rejected
Text patch forward/reverse: exact

magnolie-organizer-windows/app/web/anwendung.js
source Gitblob 335b7d70205bed892a898c87770a8a198f7f0c5a
8/13 before; 13/13 after
FAIL -> PASS GUI A-B-A rejected
FAIL -> PASS GUI clear while retrieving remains cleared
PASS -> PASS GUI A-B rejected
PASS -> PASS GUI unchanged scope accepted
PASS -> PASS GUI visibility-only change accepted
PASS -> PASS invalid region rejected
PASS -> PASS GUI invalid update does not invalidate
FAIL -> PASS GUI school opt-out/in rejected
PASS -> PASS GUI replaced book rejected
FAIL -> PASS GUI fresh request succeeds after stale reply
FAIL -> PASS MCP A-B-A rejected
PASS -> PASS MCP unchanged accepted
PASS -> PASS MCP A-B rejected
Text patch forward/reverse: exact

Die Probe extrahiert die tatsächlichen vollständigen Produktmethoden (Abruf, GUI-Callback, Auswahlhandler, Entfernen, MCP-Tooldefinition) aus den angegebenen Original-/Patchtexten. Kontrollierter JS-Isolat-Host mit Doubles für DOM, Import/Save und Native-Antwort; kein vollständiger DOM-/Native-/CI-Lauf, keine installierte Abnahme. Die Probe belegt die Entscheidung zum Importaufruf, nicht die tatsächliche verschlüsselte Speicherung. Keine erneute Ausführung der früheren Referenztests. Patch-Text vorwärts/rückwärts bytegleich im JS-Isolat; kein git apply in diesem Lauf. `node verify.mjs /pfad/zum/checkout` prüft die jeweils vorliegenden Produktdateien. Auf Originalbasis sind die neuen negativen Fälle erwartungsgemäß rot. Nach Patchanwendung müssen alle grün sein.

Kein Produkt-main-Merge, kein Release. Die sechs Regionalstufen und die separate Aktivierungssperre bleiben unverändert.