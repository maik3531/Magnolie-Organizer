# #860: Réunion und Mayotte, ergänzter Anbieter-Datenpatch

Stand: 29. November 2026. Dieser Patch gehört zum bestehenden Magnolie-Issue
[#860](https://github.com/maik3531/Magnolie-Organizer/issues/860). Er wird auf
`openpotato/openholidaysapi.data` angewendet, **nicht auf Magnolie-Produktdateien**.

## Ergebnis

Der Patch korrigiert fünf vorhandene Datensätze mit unveränderter UUID und
ergänzt fünf Mayotte-Ferienzeiträume für 2026/27. Er ändert ausschließlich
`src/fr/holidays/holidays.school.ru.csv` und
`src/fr/holidays/holidays.school.yt.csv`. `RU` bedeutet innerhalb der
französischen Untergebiete **Réunion**, nicht Russland. Land bleibt `FR`,
Gebietsbindung bleibt regional.

| Gebiet und Periode | Bisherige Anbieterdaten | Korrigierte volle Ferientage |
| --- | --- | --- |
| Réunion, Oktober 2026 | 11.-24.10.2026 | 11.-25.10.2026 |
| Réunion, Südwinter 2027 | 11.07.-15.08.2027 | 04.07.-16.08.2027 |
| Mayotte, Februar/März 2026 | 02.-08.03.2026 | 01.-08.03.2026 |
| Mayotte, Frühjahr 2026 | 26.04.-11.05.2026 | 01.-17.05.2026 |
| Mayotte, Sommer 2026 | 04.07.-21.08.2026 als mehrwöchiges `EndOfLessons` | 05.07.-23.08.2026 als `School`, mit passendem Feriennamen |

Neue Mayotte-Zeiträume: **11.-25.10.2026**, **13.12.2026-10.01.2027**,
**21.02.-07.03.2027**, **01.-17.05.2027**, **11.07.-22.08.2027**.
Die fünf neuen UUIDs sind fest im Patch enthalten. Die Datumsprüfung
unterscheidet den Unterrichtsschluss, den ersten vollen Ferientag und den
morgendlichen Wiederbeginn. Der Vorbereitungstag der Lehrkräfte verkürzt
die Schülerferien nicht.

## Amtliche Quellen und Umrechnung

1. [Académie de La Réunion: aktueller Kalender 2026/27](https://www.ac-reunion.fr/le-calendrier-scolaire).
   Bestätigt Unterrichtsschluss am 10.10.2026, Wiederbeginn am 26.10.2026 und
   Unterrichtsschluss am 03.07.2027. Die Ferien beginnen nach dem Unterricht.
2. [Réunion: Arrêté DSM 2025/84 vom 17.12.2025, Anhang](https://www.reunion.gouv.fr/contenu/telechargement/50275/378951/file/Arr%C3%AAt%C3%A9%20DSM%20n%C2%B02025-84%20du%2017.12.2025%20fixant%20les%20calendriers%20scolaires%202026-2027-2028-2029.pdf).
   Die Spalte 2027/28 nennt Schülerbeginn am 17.08.2027 und Lehrkräftebeginn
   am 16.08.2027. Zusammen mit dem Unterrichtsschluss am 03.07. ergibt das
   die vollen Schülerferientage 04.07.-16.08.2027. Der amtliche PDF-Text war
   im Suchindex lesbar; der direkte Download lieferte HTTP 503 und der
   Web-Abruf HTTP 502. Deshalb wird hier keine visuelle PDF-Prüfung behauptet.
3. [DNE-Ministerium: offizieller Datensatz](https://data.education.gouv.fr/explore/dataset/fr-en-calendrier-scolaire/),
   Datenstand **01.10.2026**, abgerufen am 29.11.2026. Originalantworten für
   2025/26 und 2026/27 sowie Metadaten sind unter `fixtures/` gebunden.
   Die sieben tatsächlich erfolgreichen amtlichen HTTP-Anfragen stehen
   mit exakten URLs und Antwort-Hashes in `source-requests.json`.
   Die Metadaten nennen `Europe/Paris` und `Licence Ouverte v2.0 (Etalab)`.
4. Die dort ausdrücklich angebotenen amtlichen Datumskalender
   [Mayotte.ics](https://fr.ftp.opendatasoft.com/openscol/fr-en-calendrier-scolaire/Mayotte.ics)
   und [Reunion.ics](https://fr.ftp.opendatasoft.com/openscol/fr-en-calendrier-scolaire/Reunion.ics)
   sind vollständig als HTTP-200-Antworten gespeichert. Alle 20 verwendeten
   Perioden aus den JSON-Snapshots werden gegen die Datumseinträge im ICS
   geprüft. Lehrkräfteperioden werden nicht als zusätzliche Schülerferien
   importiert. Die Feiertagsdaten des Anbieters werden nicht verändert.
5. [Ministerium: textlicher Kalender](https://www.education.gouv.fr/calendrier-scolaire-toutes-les-dates-des-cours-et-des-vacances-100148)
   bestätigt für Mayotte den Unterrichtsschluss am 30.04.2027 und den
   Wiederbeginn am 18.05.2027. Das stimmt mit dem aktuellen amtlichen
   JSON/ICS überein. [Service-Public](https://www.service-public.gouv.fr/particuliers/vosdroits/F31952)
   nennt dagegen den 01.05. und bezeichnet den 18.05.2027 irrtümlich als
   Montag. Dieser widersprechende Text wird nicht zur Datumsberechnung
   verwendet. Auch aus unüberprüften Farbinterpretationen des älteren
   Mayotte-PDF werden keine Feriengrenzen abgeleitet.

Für jede mehrtägige Periode wird der erste volle Tag **nach** dem genannten
Unterrichtsschluss übernommen und der letzte Tag **vor** dem Wiederbeginn.
Die Besonderheit für Kinder ohne Samstagsunterricht ist damit nicht als
eigene Schulgruppe modelliert. Das entspricht dem bisherigen französischen
Anbieterformat und den bereits geprüften Übersee-Patches in #860.

Die offizielle JSON-Zeitzone wird beachtet: ein UTC-Zeitstempel am Vorabend
darf nicht als vorheriger Kalendertag übernommen werden. Die unabhängig
gespeicherten `VALUE=DATE`-Werte im ICS kontrollieren diese Umrechnung.
Bei Réunion enthält das Ministeriums-ICS für Juli 2027 nur einen
Unterrichtsschlussmarker; das Sommerende wird deshalb ausdrücklich aus
der regionalen Verordnung ergänzt, nicht aus dem unvollständigen Marker
oder dem Vorjahr erraten.

## Basis, Anwendung und Nachprüfung

Anbieterbasis:
`a42b397470b265d3f588fe4d8ec59db04e1e9678`.
Réunion-Basisblob: `b7f9d811f371518908378e5a6f605953e1fc1c56`.
Mayotte-Basisblob: `e54a3943b875c0f30a98aa586fd7e966bd0e38e1`.
Alle SHA-256-Bindungen stehen in `source-manifest.json`.

In einer sauberen, getrennten Anbieter-Arbeitskopie auf dieser Basis:

```bash
git apply --check /absolute/path/reunion-mayotte-school-860.patch
git apply /absolute/path/reunion-mayotte-school-860.patch
python /absolute/path/audit.py /absolute/path/openholidaysapi.data
```

Tatsächlich ausgeführt:

- Vorher **1577/1779**, nachher **1794/1794** bestandene Quellprüfungen.
- **1460** Tagesvergleiche für beide Gebiete vom 01.09.2025 bis 31.08.2027.
- **20/20** amtliche JSON-/ICS-Abgleiche.
- **10/10** absichtliche Fehler erkannt, darunter ein fehlender Ferienbeginn,
  die alte Frühlingsperiode, eine um eine Woche verschobene Ferienzeit,
  Lehrer- statt Schülerende, falsches Gebiet, falscher Typ, fehlende Periode,
  UUID-Kollision und UTC-Datumsverkürzung.
- `git diff --check`, tatsächliche Vorwärts- und Rückwärtsanwendung in einer
  temporären vollständigen Anbieterbasis; beide Zieldateien bytegleich.
- Alle **146 Ferien-/Feiertags-CSV-Dateien** des Quellbaums mit **14066**
  eindeutigen Datensatz-UUIDs geprüft. Die häufig genannte Zahl 166 umfasst
  zusätzlich Länder-/Sprach-/Gebietsmetadaten.
- Zusammen mit den bereits vorhandenen PL-, CZ-, Korsika-, Guadeloupe-,
  Martinique- und Guyane-Patches konfliktfrei angewendet; danach **14101**
  eindeutige UUIDs, keine Kollision. Bindungen in `combined-patch-check.json`.

## Abnahmegrenze und nächster Integrationsschritt

Die getrennte gehostete Gegenprobe am 29.11.2026 um **09:29 Uhr MEZ**
bestätigt die alten Fehler weiterhin: FR-RU liefert beide falschen Grenzen;
FR-YT liefert alle drei alten Zeilen und keine Periode mit Beginn nach
August 2026. Beide Anfragen ergaben HTTP 200. Originalantworten, URLs,
Zeitpunkte und SHA-256 stehen unter `hosted/`. Eine erfolgreiche
HTTP-Antwort ist damit ausdrücklich kein Nachweis korrekter Ferien.

Dies ist ein geprüfter **Anbieter-Quellpatch**. Der reguläre .NET-/PostgreSQL-
Import dieser neuen RU/YT-Korrekturen, die gebietsgefilterte Anbieter-API und
die native Magnolie-Oberfläche wurden durch diesen Prüfer nicht ausgeführt.
Der Patch wird hier weder beim Anbieter veröffentlicht noch in Magnolie
freigeschaltet. Bestehende FR-Gebiets-/Cache-Schutzregeln bleiben notwendig.

Für Codex sind als konkreter Rest der lokale Anbieterimport, FR-RU/FR-YT
gegen unfiltriertes FR sowie unveränderte andere Gebiete und öffentliche
Feiertage zu prüfen. Nach einer Anbieterübernahme muss die gehostete API
dieselben UUIDs, Datumsgrenzen, Typen und Gebietscodes liefern, bevor daraus
eine bestätigte Produktabdeckung abgeleitet wird. Die getrennt laufende
CZ-Anbieterprüfung und andere Codex-Arbeiten bleiben unberührt.

Datengrundlage und Namensübersetzungen: OpenHolidays API Data, bestehende
ODbL-1.0-Lizenz. Amtliche Datumsquellen: DNE / Ministère de l'Éducation
nationale unter Licence Ouverte v2.0 sowie Académie/Préfecture de La Réunion.
