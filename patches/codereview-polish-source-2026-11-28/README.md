# #864: Polen-Korrektur an OpenHolidays PR #198 angepasst

Stand: **29.11.2026**. Dies aktualisiert den bestehenden Korrekturvorschlag aus
[`829f8734`](https://github.com/maik3531/Magnolie-Organizer/commit/829f8734931137eb7fb56101c1f7a5dab5a290e0).
Ziel ist ausschließlich die externe Datei
`openholidaysapi.data/src/pl/holidays/holidays.school.csv`.
Die Magnolie-Produktintegration und die Abnahme der gehosteten Antworten bleiben
in [#860](https://github.com/maik3531/Magnolie-Organizer/issues/860) und
[#865](https://github.com/maik3531/Magnolie-Organizer/issues/865).

## Ergebnis und Auswahl des Patches

Der offene [OpenHolidays-PR #198](https://github.com/openpotato/openholidaysapi.data/pull/198)
ergänzt zehn Datensätze einschließlich der drei bisher fehlenden landesweiten
Ferienzeiten 2026/27. Er lässt die beiden falschen Winterzuordnungen 2027 stehen
und enthält sechs falsche Winterzuordnungen 2028. Die Kürzel `LB/LU`, `PD/PK`
und `SK/SL` stehen für unterschiedliche Woiwodschaften.

**Der angepasste Hauptpatch ist [openholidays-pl-864.patch](openholidays-pl-864.patch).**
Er setzt auf dem gebundenen PR-Kopf auf und ändert nur die Regionsfelder von
fünf vorhandenen Winterferienzeilen. Alle 58 IDs, die Datumswerte, die Namen und
die übrigen Felder bleiben erhalten. Sämtliche landesweiten Zeilen bleiben
bytegleich zum PR; es werden keine Ferien doppelt angelegt.

| Vorhandener Datenstand | Genau eine passende Patchdatei |
|---|---|
| PR #198, Kopf `cb36f3b241cc91b5b76af0408e14d3d5694a1220` | [openholidays-pl-864.patch](openholidays-pl-864.patch): fünf Regionsfelder korrigieren |
| Unverändertes `develop`, `a42b397470b265d3f588fe4d8ec59db04e1e9678` | [openholidays-pl-develop-864.patch](openholidays-pl-develop-864.patch): die zehn PR-Ergänzungen samt Korrektur gemeinsam übernehmen |
| Der alte #864-Vorschlag ist bereits lokal angewandt | Den alten Patch zuerst vollständig rückwärts anwenden, dann die passende Variante auf der sauberen Basis verwenden; der Rückweg ist mitgeprüft |
| Andere oder teilweise bearbeitete CSV | Zuerst gegen die gebundenen Eingaben vergleichen; keine erzwungene oder teilweise Anwendung |

**Beide aktuellen Patchvarianten führen bytegleich zu demselben Ergebnis. Sie
werden nicht aufeinander angewandt.** Die alten Vorschlags-IDs der drei
landesweiten Zeilen werden durch die bereits in #198 verwendeten IDs ersetzt.
Der alte Patch ist unter [historical/](historical/) nur zur Reproduktion erhalten
und wird durch diese Übergabe ersetzt.

### Exakte Dateibindung

| CSV-Stand | Git-Blob |
|---|---|
| `develop` | `5e100014d14874260146bcb3b439998254574b47` |
| PR #198 | `6c25c4df4e6c5f9583634359ddba7b46eebfaa77` |
| Ergebnis beider Varianten | `fc67b05e21de96a6b91c0d59bfd3d20b419d7ec8` |
| Unverändertes Regionsverzeichnis | `c178158f3d5a9aa6b8f1efc51c13c9ff7947f9a5` |

[manifest.json](manifest.json) enthält Quellcommits, Datei-Hashes, die fünf
Änderungen und die beiden zulässigen Anwendungswege. Die ursprünglichen CSVs
und die Ergebnisdatei liegen als kleine, exakt gebundene Prüfeingaben in
[fixtures/](fixtures/).

## Fachlicher Befund

| Jahr | Woiwodschaft | ISO / Provider | Fehler in #198 | Amtlicher Sollzeitraum, einschließlich Enddatum |
|---|---|---|---|---|
| 2027 | Lubelskie | PL-06 / LB | fehlt | 01.–14.02.2027 |
| 2027 | Lubuskie | PL-08 / LU | 01.–14.02. | 15.–28.02.2027 |
| 2028 | Lubelskie | PL-06 / LB | 17.–30.01. | 14.–27.02.2028 |
| 2028 | Lubuskie | PL-08 / LU | 14.–27.02. | 17.–30.01.2028 |
| 2028 | Podkarpackie | PL-18 / PD | 17.–30.01. | 31.01.–13.02.2028 |
| 2028 | Podlaskie | PL-20 / PK | 31.01.–13.02. | 17.–30.01.2028 |
| 2028 | Śląskie | PL-24 / SK | 17.–30.01. | 14.–27.02.2028 |
| 2028 | Świętokrzyskie | PL-26 / SL | 14.–27.02. | 17.–30.01.2028 |

Für 2028 enthält der fehlerhafte PR bereits alle 16 Kürzel genau einmal. Eine
reine Anzahl- oder Eindeutigkeitsprüfung erkennt die sechs Vertauschungen daher
nicht. Der überarbeitete [probe.cjs](probe.cjs) bindet die erwarteten Termine an
unabhängig festgeschriebene ISO-Regionen und prüft zusätzlich die Namen und
Provider-Kürzel des Regionsverzeichnisses.

### Amtliche Quellen und Reichweite

Alle folgenden Quellen wurden am 29.11.2026 gegengeprüft:

- [MEN: vollständiger Kalender 2026/27, veröffentlicht 15.05.2026](https://www.gov.pl/web/edukacja/ministerstwo-edukacji-narodowej-oglosilo-kalendarz-roku-szkolnego-20262027).
  Bestätigt die drei Wintergruppen 2027, Weihnachten 23.–31.12.2026,
  Frühjahr 25.–30.03.2027 und Sommer 26.06.–31.08.2027.
- [MEN: Winterferien 2027/28, veröffentlicht 02.04.2026](https://www.gov.pl/web/edukacja/terminy-ferii-zimowych-w-roku-szkolnym-20272028).
  Bestätigt die drei Wintergruppen 2028 mit 7, 4 und 5 Woiwodschaften.
- [MEN: Winterferien 2025/26, veröffentlicht 16.01.2026](https://www.gov.pl/web/edukacja/rozpoczynamy-ferie-zimowe).
  Grundlage der erhaltenen Winter-2026-Gegenprobe aus dem bisherigen Prüfer.
- [Tatsächliches Provider-Regionsverzeichnis](https://github.com/openpotato/openholidaysapi.data/blob/cb36f3b241cc91b5b76af0408e14d3d5694a1220/src/pl/subdivisions.csv).
  Insbesondere `PD = Podkarpackie`, `PK = Podlaskie`, `SK = Śląskie` und
  `SL = Świętokrzyskie`; diese Kürzel werden nicht aus den Namen geraten.
- [Amtliche konsolidierte Schuljahresverordnung, Dz.U. 2023 poz. 1211](https://eli.gov.pl/eli/DU/2023/1211/ogl/pol),
  [vollständiger amtlicher Text](https://eli.gov.pl/api/acts/DU/2023/1211/text/O/D20231211.pdf),
  § 2 Abs. 1 und § 3 Abs. 1 Nr. 1, 3, 4.
  Die späteren nationalen Ergänzungen aus #198 stimmen mit diesen Regeln
  überein: 23.–31.12.2027, 13.–18.04.2028, 24.06.–31.08.2028 und
  23.–31.12.2028. Dies ist eine Regelgegenprüfung; sie wird nicht als separat
  veröffentlichter vollständiger MEN-Kalender 2027/28 bezeichnet. Die Ausnahme
  beim Unterrichtsende, wenn der vorausgehende Donnerstag gesetzlicher
  Feiertag ist, verschiebt die geprüften Sommertermine 2027/2028 nicht.

Lokale schulfreie Tage, besondere Schultypen und unveröffentlichte spätere
Winterrotationen werden durch diesen Datenpatch nicht ergänzt. Die Enddaten
sind inklusive Kalendertage.

## Tatsächlich ausgeführte Prüfung

[results.json](results.json) wird durch [verify.py](verify.py) reproduziert.
Der Prüfer benötigt nur Node, Python ab 3.12 und Git; er installiert keine
Abhängigkeiten und ruft keine Netzquellen ab.

| Geprüfte Eingabe | Alter Prüfer, nur bis Winter 2027 | Aktualisierter Prüfer |
|---|---:|---:|
| Unveränderte Anbieterbasis | 33/83 | 52/182 |
| PR #198 ohne Korrektur | 81/83 | **174/182** |
| PR #198 mit Folgepatch | 83/83 | **182/182** |

Die 182 Anforderungen bestehen aus 48 einzelnen Winterzuordnungen für
2026–2028, 112 nationalen Gebiet-/Intervallzuordnungen sowie 22
Struktur-/Mappingprüfungen. Die acht roten Anforderungen des PR sind die acht
oben benannten falschen oder fehlenden Regionalzuordnungen, nicht acht
zusätzliche CSV-Zeilen. Die deutlich höhere Fehlerzahl der alten Anbieterbasis
zählt auch jeden fehlenden landesweiten Zeitraum je Region.

Zusätzlich tatsächlich ausgeführt:

- Beide Patchvarianten mit `git apply --check` vorwärts angewandt; vollständiger
  CSV-Abgleich und byteidentische Rücknahme auf ihrer jeweiligen Basis.
- Alle **172 Quelldateien, darunter 166 CSVs**, vorwärts/rückwärts verglichen:
  geändert wird ausschließlich die polnische Schulferien-CSV. Alle **36
  Dateien mit gesetzlichen Feiertagen** und alle anderen Länder bleiben gleich.
- Alle **14.071 Ferien-/Feiertags-UUIDs** im korrigierten Quellbestand eindeutig.
  Der Folgepatch erhält die Zeilenzahl und alle IDs des PR unverändert; die
  `develop`-Variante fügt ausschließlich die zehn IDs aus #198 hinzu.
- Zweite Anwendung, falsche Variantenwahl und Anwendung auf einem bereits mit
  Version 1 bearbeiteten Stand werden abgewiesen. Rücknahme der alten Version
  und anschließende Gesamtanwendung ergeben denselben korrigierten Inhalt.
- **12 gezielte Negativmutationen erkannt**, darunter jede der drei 2028er
  Paarvertauschungen trotz weiterhin 16 eindeutiger Regionen, die beiden
  2027er Fehler, ein verkürztes Enddatum, ein falscher Typ, ein unbekannter
  Regionscode, eine fehlende nationale Periode, doppelte nationale Ferien mit
  alter Vorschlags-ID, doppelte UUID und vertauschte ISO-Zuordnung.

### Reproduktion

Im externen Daten-Checkout zuerst die gebundenen Objekte bereitstellen:

```sh
git fetch origin a42b397470b265d3f588fe4d8ec59db04e1e9678
git fetch origin pull/198/head
```

Der zweite Befehl muss weiterhin den dokumentierten Kopf `cb36f3b2…` liefern.
Bei einem inzwischen veränderten PR ist zunächst der neue Stand zu vergleichen.

```sh
python /pfad/zur/uebergabe/verify.py /pfad/zu/openholidaysapi.data
node /pfad/zur/uebergabe/probe.cjs \
  /pfad/zu/openholidaysapi.data/src/pl/holidays/holidays.school.csv \
  /pfad/zu/openholidaysapi.data/src/pl/subdivisions.csv
```

`verify.py` arbeitet ausschließlich in temporären vollständigen Git-Snapshots;
der angegebene Daten-Checkout wird nicht verändert. Der direkte Node-Prüfer
zeigt auf der unkorrigierten Basis bewusst die noch vorhandenen Fehler.
Für eine tatsächliche Übernahme ausschließlich die zur Basis passende
Patchdatei aus der Tabelle verwenden und zuerst `git apply --check` ausführen.

## Beobachteter öffentlicher API-Stand

Der separat gebundene [Liveabruf](evidence/live-2026-11-29/manifest.json) vom
**29.11.2026 um 20:28 MEZ** liefert trotz dreimal HTTP 200:

| Abfrage | Beobachtetes Ergebnis |
|---|---|
| Polnisches Regionsverzeichnis | 16 Woiwodschaften, Provider-Codes wie in der CSV |
| Schuljahr 01.09.2026–31.08.2027 | Drei Winterblöcke; Lubelskie fehlt, Lubuskie ist falsch; alle drei nationalen Ferienzeiten fehlen |
| Schuljahr 01.09.2027–31.08.2028 | Leere Liste |

Die [Rohantworten und Metadaten](evidence/live-2026-11-29/) enthalten URLs,
UTC-Abrufzeiten und SHA-256; der [Regionsabgleich](evidence/live-2026-11-29/assessment.json)
weist 14 von 16 korrekten Winterzuordnungen 2027 aus. Aus diesen Antworten
wird kein Deploymentstatus abgeleitet. Sie belegen, dass die notwendigen
Korrekturen im abgefragten öffentlichen Ergebnis weiterhin fehlen.

## Übergabe, Lizenz und verbleibender Schritt

Reviewzweig: `review/openholidays-198-polish-864-20261129`.
Die überprüfte Quellpatch-Aufgabe ist abgeschlossen. Der angepasste Patch und
die Prüfnachweise werden im bestehenden #864 bereitgestellt. Die offene
Anbieterübernahme und anschließende gehostete Rückprüfung bleiben dort
nachvollziehbar; es wird kein weiteres Issue angelegt.

Diese Prüfung umfasst keinen regulären Anbieter-CLI-/Datenbankimport dieses
neuen Ergebnisses und keine Magnolie-GUI- oder Paketabnahme. Vor Wiederfreigabe
in Magnolie sind die tatsächlich veröffentlichten Daten einschließlich
Regionszuordnung, vollständiger angefragter Zeiträume und Cache-Verhalten in
#860/#865 zu prüfen. Insbesondere sind 2028er Termine kein Nachweis für
vollständige andere Jahre. Der bestehende Produktschutz wird durch die
Quellpatch-Übergabe nicht gelockert.

OpenHolidays API Data und die darauf aufbauenden CSV-Änderungen stehen unter
**ODbL 1.0**; [vollständiger vorhandener Lizenztext](OPENHOLIDAYS-DATA-LICENSE.txt).
Die zehn Datenzugänge stammen aus dem PR von
[eltos](https://github.com/eltos/openholidaysapi.data/tree/cb36f3b241cc91b5b76af0408e14d3d5694a1220),
die hiesige Bearbeitung korrigiert die Regionszuordnungen. Die amtlichen
Quellen oben dienen als Beleg für die extrahierten Kalenderfakten.
