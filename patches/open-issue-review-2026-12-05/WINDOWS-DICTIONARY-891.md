# #891 – Windows-Wörterbuchvorprüfung: aktualisierte Übertragung (07.12.2026)

Basis `e002438e3594f0102c76f7ca9370ab6602b55584`, veröffentlichter Tag v2.0.34 @ `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. [Vorheriger Patch](https://github.com/maik3531/Magnolie-Organizer/commit/d51a45ce92a2aefa605efbfa304982ed26e45862), [Fachissue](https://github.com/maik3531/Magnolie-Organizer/issues/891).

## Befund und Korrektur

Der bestehende Patch ist weiterhin nicht in main integriert. 16 ursprüngliche funktionale/Test-/README-Hunks in zehn geänderten Dateien passten textuell exakt auf main; fünf neue Dateien waren dort nicht vorhanden. Der historische ARBEITSSTAND-Hunk passt wegen fortgeschrittener Projektdokumentation nicht mehr. Auf v2.0.34 passen nur 8 von 17 ursprünglichen Änderungshunks (fünf neue Dateien fehlen auch dort). Keine blinde Anwendung auf das Release oder den privaten Paketpin.

Die aktualisierte Lieferung enthält sämtliche ursprünglichen Produkt-, Workflow-, Test- und README-Hunks, mit neu berechneten Zeilenpositionen, und ersetzt lediglich den Arbeitsstand-Nachtrag durch einen aktuellen, additiven Abschnitt. Keine inhaltliche Neuentwicklung oder Änderung der ursprünglichen Policy. Main wird nicht verändert. [Patch](891-dictionary-main.patch) · [Prüfprotokoll](891-dictionary-main-results.json).

- Geprüft: elf vorhandene vollständige Dateien vorwärts/rückwärts textuell exakt wiederhergestellt, fünf neue Dateien gegen Original-Git-Blob gebunden, 10/10 statische Quell-/Reihenfolgebedingungen; alle elf Main-Blobs gegen Git-Objekt-SHA-1 gebunden. Patch 27965 UTF-8-Bytes, Git-Blob `a421a3c5168ed6612be2d3bbac4b00edfca2f718`.
- Historischer CI-Lauf [47106037286](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47106037286), Job 144252000880, erneut im Originallog gelesen: Windows 10.0.20348.0, BLOCKED candidates=de-DE,de, Prozess-Exit 2; Warnung erlaubt ausschließlich Hosted-Transport, Anwendungsselbsttests ausdrücklich nicht ausgeführt. Beide Jobs grün, keine offizielle Signier-/Paketabnahme. Die frühere native Positivprobe ist nur ein Wörterbuchtest, nicht der Selbsttest am endgültigen ZIP.
- Quellsuche: BridgeDispatcher verwendet weiterhin die benannten Tupelfelder Correct/Suggestions; der Lokalisierungstest fängt InvalidOperationException einschließlich abgeleiteter Exceptions. Kein neuer Aufruferkonflikt in diesen gelesenen Pfaden.
- Grenzen: kein echter Git-Checkout (DNS), keine .NET-/PowerShell-Laufzeit in diesem Lauf, keine erneute CI, kein nativer Windows-/Paketlauf, keine Aussage zum privaten Quellpin. Statische Anwendung und frühere CI sind keine erneute Regression auf main. Der vorhandene Vorschlag muss integriert getestet werden. Kein Sprachpaket installieren, kein Paketbau, keine Veröffentlichung.

Nächster Schritt: ursprüngliche elf Policyfälle und bestehende Build-/Release-/Lokalisierungstests auf dem endgültigen kombinierten Kandidaten ausführen; anschließend autorisierter Windows-Kontext mit brauchbarem deutschem Wörterbuch und Exit 0 des echten --self-test aus dem exakten ZIP. #884 GUI-Abnahme und #948 MCP-Webtest getrennt halten.
