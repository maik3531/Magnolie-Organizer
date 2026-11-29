# #860: Abgeschlossene technische Abnahme des getrennten CZ-Gesamtimports

**Aktualisiert am 29.11.2026:** Der vollständige Anbieterimport einschließlich
Datenbankrücklesung und lokaler Prager API-Prüfungen ist inzwischen grün.
Die frühere Abweichung beim Datumsformat ist behoben und unten ausschließlich
als Prüfverlauf dokumentiert. Der neue RU/YT-Datenpatch verändert diesen
getrennten CZ-Nachweis nicht.

## Maßgeblicher aktueller Nachweis

Der [GitHub-Actions-Lauf 46242312554](https://github.com/maik3531/openholidaysapi/actions/runs/46242312554)
auf Harnesscommit `0b27d9ead1cf9a4c1b272f9248b550262439d7e3` wurde über die
GitHub-API und seine tatsächlichen Joblogs unabhängig zurückgelesen:
`status=completed`, `conclusion=success`. Auch die Schritte für den regulären
Vollimport und die Rücklesung der Datenbank und lokalen API sind erfolgreich.
Der Lauf endete am 29.11.2026 um 08:30:36 UTC.

Die dauerhaften Ergebnisse liegen im getrennten Anbieter-Ergebniscommit
[`297447244094afd1349890c71a0c18491863b8b8`](https://github.com/maik3531/openholidaysapi/tree/297447244094afd1349890c71a0c18491863b8b8/verification/results/2026-11-29).
Insbesondere `result.json`, `sdk-selection.json` und `hosted-result.json`
wurden direkt aus diesem unveränderlichen Commit gelesen.

| Prüfung | Nachgewiesenes Ergebnis |
| --- | --- |
| API-Korrektur | `b9fd7dc67bbe0bc18b1a979556c5e0a16bf1810c` |
| Datenkorrektur | `323e9e6086d274af99b8ee42bc851e914dd76930` |
| SDK | Explizit ausgewähltes .NET SDK `10.0.404`, `rollForward=disable` |
| Import und vollständiger Rückvergleich | **13.931 Datensätze, 36 konfigurierte Länder, bestanden** |
| `CZ-PR15`, 2027 | 8 API-Zeilen, Frühjahr 22.–28.02.2027 |
| `CZ-PR610`, 2027 | 8 API-Zeilen, Frühjahr 01.–07.03.2027 |
| `CZ-PR15`, 2028 | 5 API-Zeilen, Frühjahr 06.–12.03.2028 |
| `CZ-PR610`, 2028 | 5 API-Zeilen, Frühjahr 13.–19.03.2028 |
| Gesetzliche CZ-Feiertage | Beide geprüften Jahre mit je 14 Quellzeilen bestätigt |

Der ausführliche [Abschlussvermerk in #860](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7252777362)
verknüpft die Anbieter-PRs, die API-Antworten und das vollständige Artefakt
[`15302597581`](https://github.com/maik3531/openholidaysapi/actions/runs/46242312554/artifacts/15302597581).
Der SHA-256-Wert des Artefakts im erfolgreichen Upload-Log lautet
`1455f151eaa60a6f84091c6c05cdace5fe8931f5ff432ec365896ae58a06a620`.
Dieser Review hat den grünen Import nicht erneut gestartet.

## Verbleibende Grenze: öffentliche Anbieterübernahme

Der getrennte gehostete GET-Schritt des grünen Laufs meldet am 29.11.2026 um
**09:30:28 Uhr MEZ** für `/Groups?countryIsoCode=CZ` weiterhin HTTP 200 und
eine leere Liste. Sein Status ist `awaiting_provider_deployment`;
`provider_deployment` lautet `not performed`.

Das ist die dokumentierte Live-Beobachtung dieses Laufs, keine neue
Produktivabfrage zu einem späteren Zeitpunkt. Die abgeschlossene lokale
Abnahme ersetzt weder Anbieterübernahme noch Produktivimport. Eine
Freischaltung bleibt an die korrigierten gehosteten Gruppen-/Ferienantworten
gebunden.

Der spätere [Kommentar 7253239921](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7253239921)
verweist noch auf den roten Vorläufer `46241418516`. Für den technischen
Abnahmestand sind der erfolgreich abgeschlossene Lauf `46242312554` und
sein gebundener Ergebniscommit maßgeblich; es besteht deshalb kein offener
Auftrag mehr, denselben Schweizer Datumsvergleich einzugrenzen.

## Historie: Datumsformat im roten Vorläufer

Der [frühere Lauf 46241418516](https://github.com/maik3531/openholidaysapi/actions/runs/46241418516)
auf Prüfcommit `e88dd693e5f89310284faacfda35d166815d58ca` hatte bereits alle
36 konfigurierten Länder erfolgreich importiert. Er scheiterte anschließend
beim Wertevergleich. Seine Artefakte enthalten **13.931 erwartete und
13.931 importierte UUIDs**, ohne fehlende oder zusätzliche IDs.

Der damalige unabhängige Vergleich aller vier Werte (Land, Beginn, Ende,
Typ) lokalisierte genau **eine** Abweichung:

| UUID / Feld | Unveränderte Anbieter-CSV | Datenbank |
| --- | --- | --- |
| `ce88e3b3-0a0e-46dc-998a-7362e244d8d6`, CH-ZG, StartDate | `2029-04-4` | `2029-04-04` |

Betroffene Quelle:
`src/ch/holidays/holidays.school.zg.csv` auf Anbieterbasis
`a42b397470b265d3f588fe4d8ec59db04e1e9678`.
Der Importer normalisiert das Datumsformat. Der damalige Prüfaufbau
verglich es mit dem unveränderten CSV-String und brach deshalb ab.
Die lokalen Prager API-Prüfungen liefen in diesem Vorläufer noch nicht.
Im abschließenden grünen Lauf werden Kalenderdaten verglichen; die eine
Schreibweisennormalisierung ist explizit in `result.json` und dem Manifest
protokolliert. Die Anbieterpatches selbst wurden dafür nicht verändert.

Beleg: [Artefakt 15301484410](https://github.com/maik3531/openholidaysapi/actions/runs/46241418516/artifacts/15301484410),
`expected-holidays.json`, `imported-holidays.csv`, `verify-failure.json`,
`import-process.json`, `hosted-result.json`. Diese Ursprungsartefakte und
die fremde Prüfaufgabe bleiben unverändert. Ihre frühere Grenze ist durch
die oben belegte vollständige grüne API-Abnahme aufgehoben; der getrennte
Produktivnachweis steht weiter aus.
