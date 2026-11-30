# #860 – MŠMT-CI: unabhängige Protokoll- und Quellstandsprüfung

## Endergebnis

Der abschließende [Lauf 46412845386](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46412845386) ist vollständig erfolgreich. Alle drei Jobs wurden auf **`84347a2a1ca7b2d53804cfa5e59e60bfc2fce827`** ausgeführt; der Kandidatenbaum lautet `5b47f511691742145c057da1ab138cfa9b589bca`. Maßgeblicher Zusatzpatch: **`b7969665a3445081e4b9f745877b1e6599bd94d3507d867b51d59be105e0f442`**.

Die vollständigen GitHub-Textprotokolle wurden ohne inhaltliche Änderung als UTF-8 gespeichert. `CI-SUMMARY.json` enthält die daraus unabhängig extrahierten Ergebnisse, die abgeschlossenen Job-/Run-Zustände, alle Quellenbindungen und Protokollhashes. `SHA256SUMS` bindet sämtliche Dateien der schlanken Veröffentlichungsliste; die Prüfsummenliste referenziert sich nicht selbst.

## Tatsächlich bestandene Prüfungen des finalen Kandidaten

| Bereich | Ergebnis | Originaljob |
| --- | --- | --- |
| Desktop-JavaScript, neun Suiten | **684/684** | 141828928394 |
| Native Setup- und Sprachkataloge | **397/397**, 20 UI-Sprachen | 141828928394 |
| Python-Kalenderregression | **119/119** | 141828928394 |
| Tatsächliche C#-Kalenderbrücke | **149/149**, .NET 8.0.34 auf Linux | 141828928394 |
| Tatsächliche C#-Schulgruppenpfade | **90/90** | 141828928394 |
| macOS-DOM-Projektion | **831 Assertions** | 141828928394 |
| Vollständiger Generator und Schutzprüfungen | **105/105** | 141828928394 |
| MŠMT-Faktenprüfung | **404 Positivprüfungen, 24 abgewiesene Mutationen** | 141828928394 |
| Kotlin HolidayService | **67/67**, keine Skips | 141828928240 |
| Swift HolidayService | **57 bestanden, 1 optionaler Live-HTTP-Skip**, 58 registriert | 141828927869 |

Die neun Desktop-Suiten umfassen CZ/MŠMT 28, Mehrquellen 74, Cache 188, MCP/SaveACK 36, Coverage 44, Semantik 90, Anbieterregionen 78, Kulturregionen 36 und Kulturmotive 110 Fälle. Der Generatorbereich enthält die 17 übernommenen exklusiven Schulbereichsfälle sowie die vollständigen Alias-/Projektionsprüfungen.

Vor der CZ-Erweiterung prüft jeder Job den unveränderten vorherigen MEN-Zustand mit **51 Positivprüfungen und 31 abgewiesenen Mutationen**. Danach bestätigt die Replay-Quittung in jedem der drei finalen Joblogs **alle 24 vollständigen Produktdateihashes** gegen `manifest-final.json`. Regionalpatch `8ba24948…` und Mehrquellenpatch `b8b62602…` bleiben gebundene Vorgänger. Derselbe Abgleich wurde auch für alle drei initialen Joblogs durchgeführt.

Swift lief tatsächlich auf arm64/macOS 15.8.2, Xcode 16.4 und Apple Swift 6.1.2. Kotlin verwendete in beiden erfolgreichen Kandidaten dieselben **10 protokollierten Compiler-Eingabehashes**; der Vergleich steht in `CI-SUMMARY.json`.

## Erster Lauf und begrenzte Korrektur

Der [erste Lauf 46412062227](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46412062227) auf `b78d1deb08b06eecc3fe711c73dc9e1e315ba561` ist absichtlich als fehlgeschlagen dokumentiert. Sein einziger fehlgeschlagener Schritt war der Setup-Vertrag: Er erwartete noch 861 geografische Auswahlmöglichkeiten. Die erweiterte Auswahl enthält 939. Das Originalprotokoll meldet entsprechend **396/397** Setup-Prüfungen.

Alle anderen Schritte dieses ersten Laufs waren erfolgreich, einschließlich beider nativen Compilerjobs, der neun Desktop-Suiten, Python, C# und der macOS-DOM-Projektion. Der zweite Kandidat korrigiert ausschließlich die Erwartung und ihre Beschriftung im Setup-Test. `candidate-transition.json` bestätigt dieselben 24 Produktdateipfade und Vorher-Hashes sowie **23 unveränderte Nachher-Hashes**. Nur `magnolie-organizer-windows/tests/setup-country-catalogs.py` unterscheidet sich. Für den finalen Kandidaten wurde der gesamte gebundene Workflow erneut ausgeführt; grüne Ergebnisse des ersten Laufs werden nicht als Ergebnis eines anderen Kandidaten ausgegeben.

## Repository-Guards

Beide zugehörigen Storage-Workflows sind vollständig erfolgreich:

- Initial: [46412062093](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46412062093), Kandidat `b78d1deb…`.
- Final: [46412845388](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46412845388), Kandidat `84347a2a…`.

Zusätzlich wurde die vorhandene Repository-Prüfung lokal über die **vollständige Historie von Produkt-main `8b319a8fa90a59f3124554b5275a3b340b1cdc62` bis zum finalen Kandidaten** ausgeführt: **12 Commits, 655 Einträge, keine Verletzung**. Das unveränderte Ergebnis steht in `full-history-guard-final.log`.

## Grenzen

Die C#-Prüfungen kompilieren tatsächliche Brückenmethoden auf einem Linux-Host; sie sind keine installierte Windows-GUI-Abnahme. Die Kotlin-Prüfung ist ein JVM-Service-/JUnit-Lauf und keine Geräte- oder APK-Abnahme. Der macOS-DOM-Test verwendet jsdom/V8; er beweist weder WKWebView-Geometrie noch eine installierte Anwendung. Der Swift-Live-HTTP-Test bleibt ausdrücklich optional und wurde übersprungen.

Die MŠMT-Prüfungen innerhalb der CI sind offline. Die zweimaligen Originalquellenabrufe und Original-/Identitätsprüfungen sind getrennt im Quellenpaket dokumentiert. Diese CI belegt den angegebenen engen Produktumfang und beendet weder das Monitoring für alle Länder, Regionen, Schularten, Jahrgänge und Kulturregeln noch erteilt sie eine Veröffentlichungsfreigabe.
