# #860 – MŠMT-Mehrquellenpatch: Prüfstand und Grenzen

## Maßgeblicher Stand

- Endgültiger geprüfter Kandidat: `84347a2a1ca7b2d53804cfa5e59e60bfc2fce827`, Baum `5b47f511691742145c057da1ab138cfa9b589bca`.
- [Vollständiger CI-Lauf 46412845386](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46412845386), [Repository-Guard 46412845388](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46412845388).
- Produkt-main als Basis: `8b319a8fa90a59f3124554b5275a3b340b1cdc62`.
- Unveränderte Vorgänger: Regionalpatch `8ba24948fc37f95989c742a4d43c7af5ac1074ceb72eaf411268488ea1fc8f2d`, Mehrquellenpatch `b8b626028ca0a6d8449a3c22a4acd7a46122db5852bc787aaa6c482398783d1c`.
- MŠMT-Zusatzpatch: **24 Dateien, 734.765 Bytes**, SHA-256 `b7969665a3445081e4b9f745877b1e6599bd94d3507d867b51d59be105e0f442`.
- Kalenderprofil: `cz-msmt-general`, Revision `311c2e2bd724c7c25d82ba70b0c0ac4be37e9c8d7c88fca3eb42b79ecadb63f1`.

Jeder CI-Job rekonstruiert die drei gebundenen Patches und prüft sämtliche vollständigen Vorher-/Nachher-Dateihashes. Der unveränderte MEN-Prüfer läuft am früheren passenden Zwischenstand, vor der CZ-Erweiterung. Danach prüfen der vollständige neue Generatorvertrag und tatsächliche Plattformtests die neue Kombination. Alle Originalprotokolle und ihre Hashes werden unter `ci/` erhalten.

## Ergebnisse des vollständigen abschließenden Laufs

| Prüfbereich | Ergebnis |
| --- | ---: |
| Tatsächliche Desktop-Skripte, neun Suiten | 684/684 |
| Darin neue MŠMT-/Prag-Auswahl-, Import-, Cache- und Save-Fälle | 28/28 |
| Python, vollständige bestehende Kalenderregression | 119/119 |
| C#, tatsächlicher extrahierter Bridge-/Parserpfad | 149/149 |
| C#, bestehende Schulgruppenfälle | 90/90 |
| Kotlin, vollständige tatsächliche HolidayService-Testklasse auf JVM | 67/67, keine Skips |
| Swift, tatsächliche HolidayServiceTests auf Apple-Runner | 57 bestanden; ein bestehender optionaler Live-HTTP-Skip |
| macOS, tatsächliche erzeugte UI im DOM-Host | 831 Assertions |
| Setup/Kataloge, alle 20 UI-Sprachen | 397/397 |
| Vollständiger Generator-/MŠMT-Profilvertrag | 105/105 |
| Darin historische exklusive Schulbereiche | 17/17 |
| Darin vollständige Generator-Aliasfälle | 20/20 |
| Unveränderte MEN-Generatorprüfung vor CZ-Anwendung | 51 positive Checks und 31 abgewiesene Mutationen |
| Amtliche MŠMT-Fakten | 404 positive Checks und 24 abgewiesene Mutationen |

Zusätzlich: 88 Original-/Format-/Identitätsprüfungen, zweimaliger erneuter Abruf aller vier Ministeriumsressourcen mit identischen Fakten und Bytes, deterministischer Wiederaufbau der fünf normalisierten Dateien. Diese Aussagen sind durch [Quellenberichte](../sources/msmt/README.md) und die dort gebundenen Prüfprotokolle begrenzt. HTML/PDF und wiederholte Abrufe sind keine zweite unabhängige Ursprungsbehörde.

[Unabhängiger Code-Review](CODE-REVIEW.md), [Bindungen](code-review-bindings.json) und [zusätzliche tatsächliche Python-Einstiegsprobe](native-python-review.json): 17/17 gezielte Eingangs-/Regions-/Aliasfälle. Keine Produktänderung durch den Reviewer. Die spätere Zweizeilen-Testkorrektur wurde gesondert geprüft, ohne unveränderte Prüfungen vorsorglich zu wiederholen.

## Erster Lauf und gezielte Korrektur

[Initialer CI-Lauf 46412062227](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46412062227) auf `b78d1deb08b06eecc3fe711c73dc9e1e315ba561`, Baum `4c29cec27cf703855866384b844729003365dcc9`, Patch `4e2a26b3564d1b3f4cb136d040bacd7f7bb922b945663fdcd17eb02372dc8246`: genau ein fehlgeschlagener Setup-Check (396/397). Er erwartete noch 861 geografische Auswahlwerte. Tatsächlich sind es nach der CZ-Erweiterung 939: 51 DACH + 794 ursprüngliche Anbietergebiete + 16 PL + 78 CZ. Die exakte Listenidentitätsprüfung blieb bestehen. Ausschließlich Erwartungszahl und Beschreibung wurden korrigiert; alle übrigen 23 Produktdateien sind identisch. Alle anderen Schritte dieses ersten Laufs waren bereits erfolgreich, einschließlich beider nativer Compilerjobs und beider C#-Hosts. Der endgültige Stand wurde durch den vollständigen Gate-Ablauf nochmals geprüft. Beide Läufe und ihre gesonderten Bindungen bleiben erhalten.

Der vollständige Repository-Guard auf main → finalem Kandidaten prüfte 12 Commits/655 Einträge ohne Verletzung. Die über 5 MiB große rekonstruierte Regionalpatch-Gesamtdatei bleibt ausschließlich im temporären Checkout; im Repository liegen weiterhin die früher geprüften Teilpatches. Normale Leerzeilen-Diffkontexte im Patchtext sind keine eingeführten Leerzeichen in Produktquellen; `git diff --check` läuft nach Anwendung auf den Produktdateien.

## Genau freigegebener fachlicher Umfang

Der direkte MŠMT-Snapshot enthält 23 veröffentlichte Intervalle für 76 Bezirke und zwei eigene Prager Schulferiengruppen. 2026 nur Herbst und Weihnachten, 2027 Intervalle aus beiden veröffentlichten Schuljahren, 2028 veröffentlichte Zeiträume bis 3. September. Je Auswahl überlappen 2/8/5 Intervalle die Kalenderjahre 2026/2027/2028. Schulartspezifische Ausnahmen, schuleigene freie Tage und nicht veröffentlichte spätere Abschnitte sind nicht vollständig enthalten. `schoolCoverage` ist und bleibt leer.

Die Frühlingsferien gelten nach Schulsitz. Die Prager Gruppen enthalten die amtlichen 20 bzw. 37 Stadtteile. Alte pauschale CZ-PR-Ferien bleiben gespeichert, gelten aber nicht als Ferien einer konkreten neuen Gruppe. Die Public-Aliase gelten nur für öffentliche Abfrage und geografische Zuordnung; sie verleihen keine Schulferiengeltung. Die öffentliche Onlinequelle bleibt unabhängig von der lokalen amtlichen Ferienquelle. Bekannte Quellfehler, neue Publikationen und Altbestände benötigen weiterhin gezielte Prüfung.

Der MŠMT-Snapshot wird lokal verwendet. Bei einem Kalenderabruf erfolgt keine ungeprüfte Neuinterpretation einer eventuell geänderten Ministeriumsseite. Neue Quellstände brauchen eigene Freigabe und eine neue Revision. Der Schulbereichsschutz verhindert mehrdeutige gleichzeitige Freigaben; eine ausdrückliche Schulart-/Kohorten-/Trägerwahl und räumlich begrenzte Policies sind weiterhin eigenständige offene Arbeit.

## Grenzen und Fortsetzung

Servicekompilierung ist keine APK-, installierte GUI-, WKWebView- oder Geräteabnahme. C# wurde über den tatsächlichen Windows-Bridge-/Parserquellpfad auf dem .NET-Host geprüft; das ist keine Windows-Desktopinstallation. Der macOS-DOM-Host ist ein JavaScript-Projektionsnachweis. Der Android-Instrumentierungstest wurde an die neue Grenze angepasst; ein Gerätestart wurde in diesem Lauf nicht durchgeführt.

Alle 71 Länder, Regionen, Schulbereiche/Jahre und eigenständigen kulturellen Regeln bleiben im Vollständigkeitsmonitoring offen. Der sichere Abgleich und die Behandlung nachweislich falscher Altbestände bleiben offen; quellenlose historische Daten werden nicht durch bloße Quellenumstellung als geprüft erklärt. MEN-Profil, bestehende Kalender und kulturelle Motive bleiben unverändert. Weiterhin Quellenwahl vor Anbieterwertkorrekturen; keine neuen Issues, kein eigener Produkt-main-Merge und kein Release.
