# #294 – Readonly-Kalender: Quell- und Releasebindung, 06.12.2026

Basis main `6d8f35f0a3172c51178ba6a7f3e7e889edd820b9`, Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b` (05.12.2026 10:18:36 UTC), ursprünglicher Fix `8fc4c03d5024285299d8898fb48128574b273601` aus geschlossenem #291. #294 und vorhandener Nutzerbeleg 6571272814 gelesen, keine aktive Bearbeitungsmarkierung im Thread; kein offener PR. Nur lesender Abgleich, keine neue Produktimplementierung.

## Quellen
Acht vollständige Release/main-Dateipaare geprüft (Pfadpräfix magnolie-organizer-windows/), sieben identisch:
| Datei | Release-Blob | main-Blob |
|---|---|---|
| app/thunderbird/api.js | 3eebb043adcf7a2a1b939525d645d8d34daa5100 | identisch |
| ThunderbirdBridge.cs | aafdc9821600e07d28582e58b06ef2a721506663 | identisch |
| NextcloudDav.cs | c07a88c6add85f2400c509069af9530dabcbeae0 | identisch |
| BridgeDispatcher.Sync.cs | e490cfbaedd64090860582abb3f0acd10863b9aa | 7bdcb936d8e09396f26adb806fdfb18856480bd5 |
| app/thunderbird/manifest.json | 143b63714b6f783969e697cd1f01389a2f3a272d | identisch |
| tests/NextcloudDavTests.cs | 289242438c6b434fd4423378143796414a60a8c7 | identisch |
| tests/ThunderbirdBridgeTests.cs | fb933fc9b4ce87f92ccac22be4955c88c3f53fcc | identisch |
| tests/thunderbird-bridge.js | 35ebe7cacc9868024093c0f8ac50ac852d21ea29 | identisch |

Bridge api.js identisch auch zum Originalfix 8fc4c03d; Manifest 1.2.6. Source-discovery lässt aktive HTTPS-Readonly-Kalender zu; Aufgabenfähigkeit false, ReadOnly an C# weitergegeben und an DAV-Client gebunden. C#-Guard gegen PUT/DELETE, keine Standardzielzuordnung für Readonly; Regressionstestquellen enthalten Wiederholungsimport, lokales Editieren/Ausblenden, entfernte Events und Mutationsschutz. Keine neue C#-Ausführung. Alter Fix nicht nochmals anwenden. #291 geschlossen; #156 native Linux-Rechte/Schreibquittung und #278 Commitquittung getrennt.

## Ausgeführt
14/14 V8-Bedingungen an vollständigem unverändertem Produkt-JS, auf drei identischen Quellpins (14 verschiedene Bedingungen, nicht 42 unabhängige). Der gesicherte [Probe](294-readonly-probe.cjs) wurde ebenfalls tatsächlich auf main ausgeführt, [Ergebnis](294-readonly-results.json). Synthetische Mozilla-Module, URL-Double für einfache absolute Test-URLs, ASCII-TextEncoder-Double, keine echte Provider-/URL-Engine-/JSDOM-/Windows-/C#-Ausführung. GET und REPORT gelangen an Double; Readonly-PUT/DELETE nicht; bewusst beschreibbarer synthetischer Kalender behält PUT; nach Rechtewechsel wird DELETE abgewiesen. Keine realen Konten/Netz-/Dateimutationen.

## Paketbindung und Rest
Release-API liefert folgende deklarierte SHA256-Assetdigests für Windows 2.0.34:
- Setup x64: b328140b4fee65aebc51d9d63e7b599d0d15db668953d3958845b28174b55895
- x64.zip: c0fdfdefeec08a478c579ec71a561f71222bf524965c681739cda1f76bc591a1
- Source.zip: a96268e13dbaf615493dca0626d5103d13369a93403f94bd92710c00f6ad4369

Das sind GitHub-Metadaten, keine unabhängig geladenen/entpackten/gehashten Paketbytes. Git-DNS blockiert (git ls-remote: Could not resolve host github.com), dotnet nicht verfügbar. Damit ist die veröffentlichte Tag-Quelle samt Version und angebotener Paketidentität belegt, nicht der eingebettete XPI-/EXE-Inhalt oder eine Installation. Persönlicher Anzeige-/Bedienbeleg im Issue gilt nur für die damalige Test-EXE. Offene Abnahme: exakte Direct-/Store-Bytes und tatsächliche Bridgeversion, autorisierte ausgewählte Google-Readonly-Quelle, unveränderte Auswahl, native SaveACK/Datei-Readback und Kalenderwoche, null Providerwrites. Keine persönliche Auswahl erweitert, keine Veröffentlichung oder Produkt-main-Übernahme. #294 bleibt offen, kein neuer Quellpatch.

## Parallelfortschritt (nur Fremdbeleg)
#935 geschlossen: laut Kommentar 7463299193 9 lokale Fälle, drei statt vier Originalprüfungen, 12-s-WLAN-Quellprobe nach 10,853 s beendet, Backupabschnitt ab Eintritt 1,722 s; keine eigene Laufzeitmessung. #942/#943/#944 geschlossen, main-Delta 9564bd9f / 85ee3b7b / 6d8f35f0 enthält die betreffenden Linux-Quelländerungen; Fremdtests in jeweiligen Issues, #914/#936 Paket-/Routenrest. Kein konkurrierender Patch.
