# macOS: native Regionalantworten – #258

## Anlass und Umfang

Ausgangsbasis war `1e015f5cb9d02a2902d8873c2d406e9e813ad2e9`.
Die zwischenzeitlichen Main-Änderungen bis einschließlich
`dad55cdf78a369d99f790f2482c01182a6088417` sind erhalten. Der abschließend
nativ geprüfte Integrationsstand ist
`0e6e068c57ec4651088fa2a8290a7ada8966afc1`
(Tree `13f44ace51b1693ba6c04c5c963dd093566d162c`).

Der bisherige kumulative Regionalpatch aus `21aacd4d` verankert lokale
Termin-/Aufgabenzeiten vor dem Zonenwechsel und sperrt einen zweiten
Regionalauftrag über Formularwechsel hinweg. Seine Antwort war jedoch nicht
an den Auftrag gebunden. Die Gegenprobe mit der vollständigen erzeugten UI
nahm eine Antwort ohne Kennung an und gab den aktuellen Vorgang frei.

Eine zweite Gegenprobe bestätigte: Während der native Regional-ACK fehlt,
kann eine gewöhnliche Notizspeicherung die alte UI-Zone zurückschreiben.
Der Regionalknopf war dabei weiterhin gesperrt. Die Antwortprüfung muss daher
auch die gewöhnliche Speicherwarteschlange und die Beenden-Bestätigung halten.

Diese Änderung enthält den bisherigen kumulativen Anker-/Einzelflugpatch.
Die älteren Einzelpatches dürfen nicht zusätzlich angewendet werden.
Änderungen betreffen ausschließlich die Mac-Projektion, ihren nativen
Regionalvertrag und zugehörige Prüfungen. Die gemeinsame Desktopquelle wird
nicht verändert.

## Verbindlicher Antwortablauf

1. Der aktuelle Buchstand erhält bei einem Zonenwechsel die bisherigen
   lokalen Zeitanker. Der Regionalauftrag folgt erst auf den dauerhaften
   normalen SaveACK.
2. Jeder Regionalauftrag erhält eine eigene `requestId`. Der native
   `Request` verlangt eine nicht leere Zeichenkette mit höchstens 1.024
   UTF-8-Bytes. Der Auftrag bleibt an das aktuelle UI-Buch gebunden.
3. `RegionalSettingsTransaction.commit` verwendet die vorhandene native
   Validierung, Zusammenführung, Verschlüsselung und `AtomicStore.commit`.
   Die Erfolgsantwort mit derselben Kennung entsteht erst nach dem Commit.
   Auch der echte Fehlerpfad verwendet den gemeinsamen Antwortdienst.
4. Die UI nimmt nur die Kennung des laufenden Auftrags und einen booleschen
   Ergebniswert an. Erfolg muss alle acht angeforderten Regionalwerte exakt
   bestätigen. Fehlende, zusätzliche oder abweichende Werte sind keine
   Bestätigung. Alte, fremde, doppelte und unvollständige Antworten lösen
   weder die Sperre noch eine Übernahme in ein anderes Buch aus.
5. Solange die Antwort fehlt, warten Formular, gewöhnliche Speicherung,
   daran gebundene Folgeaktionen und `beenden_bereit`. Änderungen bleiben im
   Modell; eine Uhrzeitänderung oder Wartefrist stellt keinen ACK her.
6. Nach passendem Erfolg werden aufgeschobene Änderungen mit den bestätigten
   Regionalwerten erneut serialisiert. Nach bestätigtem Fehler bleibt die
   bisherige Zone erhalten. Beenden wird erst nach dem anschließenden
   dauerhaften SaveACK bestätigt. Ein verlorener ACK gibt keinen Schreibweg
   automatisch frei.

## Tatsächlich ausgeführte Hostprüfung

Die vollständige Projektion auf Linux/JSDOM reproduzierte beide Fehler:

- Antwort ohne Kennung: bisheriger kumulativer Patch scheitert nach acht
  bestandenen Prüfungen an der vorzeitig freigegebenen Formularsperre.
- Normale Speicherung während fehlender Antwort: Zwischenstand mit bereits
  ergänzter Kennung scheitert nach 54 Prüfungen; zwei statt eines Saves,
  wobei der zusätzliche Save die alte Zone enthält.

Mit dem vollständigen Fix bestehen **84 Antwortprüfungen** und die
**86 bisherigen Recovery-/Regional-/Tastaturprüfungen**. Beide Programme
laufen im regulären `test_recovery_regional_keyboard_contract` gegen die
vollständige aktuelle Projektion. Die vorhandene Prüfung verweigert außerdem
weiterhin eine geänderte kanonische Regionalvorlage, statt ihren nativen
Vertrag zu erraten. Git-Diff-/Python-Syntaxprüfungen sind bestanden.

Diese Hostnachweise verwenden synthetische native Zustellung und sind keine
macOS-Abnahme.

## Native Prüfung

Der fokussierte Workflow `macos-regional-response.yml` führt auf Apple
Silicon und Intel jeweils sieben `RegionalSettingsResponseTests` und zwei
`RegionalSettingsWebKitTests` aus. Die WebKit-Fälle laden die vollständige
erzeugte UI und benutzen echte WebKit-Nachrichten, `Request`, den produktiven
Regionaldienst, `OrdinarySaveEpochPolicy` und private `AtomicStore`-Dateien.
Nur die Zustellung der bereits nativ erzeugten Antwort wird gezielt verzögert
oder wiederholt.

Geprüft werden positive/negative Antworten, strikte Kennungs-/Inhaltsprüfung,
fehlender ACK und Formularneuaufbau, alte/zweite Antworten, TZID-/DUE-Anker,
unveränderte UTC-Einträge, ein echter Dateikonflikt, verschlüsselte Speicherung,
zwischenzeitliche Notizänderungen, Beenden nach SaveACK und bytegleiches
Wiederlesen mit einem neuen Store.

```sh
swift build --build-tests --jobs 2
MACOS_BETA_UI_PATH="$PWD/Generated" \
  swift test --skip-build --jobs 2 --filter 'RegionalSettings(Response|WebKit)Tests'
```

Die vorhandene Projektionsvorbereitung muss zuvor abgeschlossen sein.
Fehlende UI ist ein Testfehler. Der Ergebnisprüfer verlangt alle neun
konkreten Testnamen, beide abgeschlossenen Suites, neun Tests ohne Fehler
oder Skips sowie den richtigen Commit, Darwin und die erwartete Architektur.
Build und Ausführung sind getrennt. Protokolle, Quellbindung und
Projektionsmanifeste werden als Actions-Artefakt aufbewahrt.

## Ausgewertete native Ergebnisse vom 12. Dezember 2026

Der [abschließende Integrationslauf 48958525368](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48958525368)
prüfte den oben genannten Commit einschließlich der zwischenzeitlich
übernommenen Archiv-/Verschlüsselungsänderung. Beide Original-Jobprotokolle
wurden ausgewertet; die neun erwarteten Testnamen sind einzeln als bestanden
enthalten.

| Umgebung | Swift-Fälle | WKWebView-Fälle | Fehler / Skips | Build | XCTest-Zeit |
| --- | ---: | ---: | --- | ---: | ---: |
| [Apple Silicon, ARM64](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48958525368/job/150583191551), macOS 15.8.3 / 24H241 | 7 bestanden | 2 bestanden | 0 / 0 | 59,79 s | 3,074 s |
| [Intel, x86_64](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48958525368/job/150583191957), macOS 15.8.3 / 24H241 | 7 bestanden | 2 bestanden | 0 / 0 | 205,56 s | 6,789 s |

Beide Ergebnisprüfer und die anschließende Kontrolle der Projektion sowie
der Quellbindung über 4.278 erfasste Dateien sind erfolgreich. Die erneute
Hostprüfung nach dem Main-Nachzug besteht ebenfalls: 84 Antwortchecks,
86 bestehende Checks und die Vorlagendriftprüfung. Der
[vorherige Lauf 48958101276](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48958101276)
auf `cd33560d8184e45eaf227f3cb38e47ea6489a1b5` bestand bereits auf beiden
Architekturen; wegen der geänderten Verschlüsselungsquelle wurde danach der
zusammengeführte Stand gezielt erneut geprüft.

Die vollständigen Nachweise sind in den Actions-Artefakten gespeichert:

- [ARM64, Artefakt 16610437380](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48958525368/artifacts/16610437380),
  SHA-256 `99faa5153ac0fbd774d46d3303a4e0ea9bcbf74d1adeebe847c9fd7af34a413b`.
- [Intel, Artefakt 16609359827](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48958525368/artifacts/16609359827),
  SHA-256 `70a623ae3c2f9a18b2118a310849c46f07a95191201276842ab752d5a727c6ec`.

Die Artefakte enthalten Umgebung, Quell- und Projektionsmanifeste,
Build-/Testprotokolle und den maschinenlesbaren Ergebnisnachweis. Ihre
Aufbewahrungsfrist endet am 26. Dezember 2026. Die abschließende
Dokumentationsfortschreibung verändert ausschließlich diesen Bericht und
`ARBEITSSTAND.md`; Produktquellen, Tests und Workflow bleiben bytegleich zum
nativ geprüften Commit. Die Änderung gehört zu
[PR #1054](https://github.com/maik3531/Magnolie-Organizer/pull/1054).

## Grenzen

Die WKWebView-Prüfung ist eine native Integration der produktiven Komponenten
in einer isolierten Testumgebung. Sie ersetzt nicht die Bedienabnahme eines
installierten App-Pakets oder die vollständige Erledigung von #258.
Der allgemeine native Zeitzonenmanagement-Dialog, Ersteinrichtung und andere
Plattformen bleiben eigener Umfang. Es werden keine Pakete veröffentlicht.
