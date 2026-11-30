# Prüfbericht – Mehrquellenkalender #860

## Gebundener Lieferstand

Produktbasis `8b319a8fa90a59f3124554b5275a3b340b1cdc62`, unveränderter Regionalpatch `8ba24948fc37f95989c742a4d43c7af5ac1074ceb72eaf411268488ea1fc8f2d`, dazu 25 Dateien aus `product-multisource-860.patch`, SHA-256 `b8b626028ca0a6d8449a3c22a4acd7a46122db5852bc787aaa6c482398783d1c`.

Der abschließende Prüfkandidat ist `ffa40f55861b0307aacfda733ff675ca3915dd50`, Baum `c7a525b8419b473d57c81d7121045e8f8a0d3bb0`. Der per GitHub-API veröffentlichte Baum wurde vollständig zurückgeholt und ist bytegleich zum lokal geprüften Baum. Die Manifestbindung prüft vollständige Vorher-/Nachher-Dateihashes; eine zweite Prüfung bestätigte alle 24 ursprünglichen Produktdateien und die unveränderte Regionalpatch-Kette. Die einzige spätere Änderung ist der 25. Pfad `holiday-cache-mcp.js`, dessen erwartete Regionspflicht Polen einschließt.

## Erster Compilerlauf und korrigierte Testerwartung

[Run 46396043834](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46396043834) prüfte `fc1dab34f201484a0c89ddf5373bc06d9cda8da7`. Python 113/113, C#-Abruf 144/144, C#-Schulgruppen 90/90, Kotlin 62/62 und Swift 52 bestanden mit einem ausdrücklich optionalen Live-HTTP-Skip. Quellen-/Generator- sowie Setup-/Sprachprüfungen bestanden ebenfalls. Der Desktopjob war insgesamt **fehlgeschlagen**: Nach 74/74 neuen Mehrquellen- und 188/188 Cache-Fällen erwartete ein alter MCP-Test für Polen fälschlich `regionErforderlich=false`. Die neue konkrete Regionswahl benötigt `true`.

Die Erwartung wurde gezielt berichtigt, nicht die Produktlogik abgeschwächt. Lokal wiederholt: Mehrquellen 74/74, Cache 188/188, MCP 36/36, Coverage-Vertrag 44/44 und Semantik 90/90. Die Produktdateien und nativen Testeingaben des zweiten Laufs sind bytegleich zum ersten; der neue MCP-Test ist zusätzlich im Manifest gebunden. Logs des ersten Laufs bleiben für diese Fehlergeschichte unter `ci/46396043834` erhalten.

## Abschließender Prüflauf

[Run 46397276276](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46397276276) ist auf dem exakten Kandidaten `ffa40f55861b0307aacfda733ff675ca3915dd50` mit allen drei Jobs erfolgreich abgeschlossen. Die Ergebnisse wurden über die GitHub-API und die vollständigen Joblogs zurückgelesen.

| Prüfung | Tatsächliches Ergebnis |
| --- | --- |
| Beide Desktopskripte, acht Testsuiten | **656/656**: Mehrquellen 74, Cache 188, MCP 36, Coverage-Vertrag 44, Semantik 90, Providerregionen 78, Kulturregionen 36, Kulturmotive 110 |
| Python-Abrufpfade | **113/113** |
| C#-Abruf und Parser | **144/144**, tatsächliche Produktmethoden, .NET 8.0.34 unter Linux |
| C#-Schulgruppen-/Regionstests | **90/90** |
| Kotlin/JUnit-Diensthost | **62/62**, keine Fehler/Skips, vollständige Quellbindungen unverändert |
| Swift-Dienst auf macOS arm64 | **52 bestanden, 1 erwarteter optionaler Live-HTTP-Skip**, 53 registrierte Tests, keine Fehler; Release-Build mit Xcode 16.4 / Swift 6.1.2 |
| Länder-/Regions- und Sprachkataloge | **373/373**, alle 20 UI-Sprachen, 16 polnische Regionen und insgesamt 861 geografische Setup-Auswahlen |
| Generator und Quellenbindung | **51 Prüfungen und 31 verworfene Mutationen**, alle zehn erzeugten Dateien aktuell |

Kotlin und Swift wurden in beiden Runs tatsächlich kompiliert und geprüft. Ihre jeweiligen Quelldatei- und Testeingabehashes stimmen zwischen beiden Runs exakt überein. Die zweite vollständige Prüfung bestätigt den aktualisierten MCP-Vertrag mit allen weiteren Desktopprüfungen. Die Textlogs und Zusammenfassungen unter `ci/46397276276` bleiben dauerhaft Teil dieser Lieferung; zeitlich begrenzte CI-Artefakte werden zusätzlich mit Kennung und Hash verlinkt.

[Repository-Guard 46397276325](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46397276325) bestand beide Jobs; Storage prüfte den Folgecommit mit drei geänderten Einträgen und bestand 66 Werkzeugtests. Zusätzlich wurde der **vollständige Bereich vom Produkt-main bis zum tatsächlichen finalen Prüfcommit** lokal geprüft: neun Commits, 610 Einträge, keine Verstöße. Der Datensatz unter `full-history-guard.json` bindet dies an die tatsächlichen entfernten Commit-IDs, nicht nur an einen lokalen Nachbau.

## Quellen und unabhängige Gegenprüfungen

119 Faktenprüfungen und fünf zurückgewiesene Negativmutationen; 69 Profil-Konvertierungsprüfungen; 51 Generator-/Ausgabeprüfungen und 31 zurückgewiesene Mutationen. Quellenstatus können gesperrt werden, ohne die Policy zu verlieren oder einen ungeprüften Fallback zu aktivieren. Die Kalenderrevision bleibt `415f6d9db3c61306f0752ccb057d12dcff4b66328ebce165982538adea256dd6`.

Die Kalender-PDFs wurden mit zwei Extraktoren und mit weiteren Veröffentlichungen derselben Behörde verglichen. Das sind unterschiedliche Prüfwege und Publikationen, keine unabhängigen Behörden. Die 36 bisherigen amtlichen Katalogländer mit 3.028 Einträgen bleiben unverändert; PL ergänzt nur das getrennte Schulferienrouting und seine 16 Regionsauswahlen. Quelle/Schulbereich, Jahresgrenzen und leere Jahres-Coverage sind ausdrücklich geprüft.

Ein unabhängiger Review bestätigte Quellenbindungen, exakte Patchpfade, Ablaufskripte, den begrenzten Null-Kontext nur der drei generierten Datendateien sowie die regional gebundene Cache-Ersetzung. Dabei gefundene Probleme wurden vor der Lieferung behoben: Generator-Sperrstatus, C#-Bytezählung bei fehlerhaftem JSON und kontrollierte Python-Behandlung falsch typisierter Datumsfelder. Die Herkunftslücke bestehender quellenloser Einträge bleibt offen dokumentiert.

## Grenzen

Diese Nachweise betreffen den tatsächlichen Python-Abruf, reale C#-Methoden mit .NET unter Linux, die Swift-Diensttests auf macOS, den Kotlin/JUnit-Diensthost und die beiden vollständigen Desktopskripte im DOM-Prüfhost. Sie ersetzen keine installierte GUI-/WebKit-, Windows-Geräte- oder Android-APK-Abnahme. Der optionale Swift-Live-HTTP-Test bleibt separat ausgewiesen. Neue MEN-Publikationen sind erneut zu prüfen; der eingebettete Datenstand ist kein Live-PDF-Abruf.

Es gibt keine bestätigte volle individuelle Schuljahresabdeckung. 2028 enthält nur veröffentlichte Winterferien. Quellenlose Altbestände werden weder verifiziert noch inhaltlich quarantänisiert; sie bleiben mit Herkunftswarnung erhalten. Die vollständige Länder-, Regionen-, Schulgruppen-, Jahres- und Kulturabdeckung sowie die Übernahme in Produkt-main bleiben offen und im Monitoring.

