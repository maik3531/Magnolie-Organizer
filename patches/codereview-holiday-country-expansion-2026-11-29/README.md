# Ergänzung: fehlende Kalenderländer — Issue #860

Nutzerauftrag vom 29.11.2026: ausdrücklich USA/England sowie Russland/Türkei
und weitere Länder berücksichtigen. Die vorige Prüfung von zwölf auswählbaren
Ländern war dafür zu eng. Dies ist der getrennte, darauf aufbauende Länderpatch.

## Konkreter Lieferumfang

**39 auswählbare Kalenderländer statt zwölf:** die bisherigen zwölf bleiben,
23 Länder mit positiv geprüften OpenHolidays-Feiertagsdaten kommen hinzu, sowie
USA, Vereinigtes Königreich, Russland und Türkei mit amtlich belegten Daten.

| Ergänzung | Tatsächlich vorbereiteter Umfang |
|---|---|
| USA | OPM-Bundesfeiertage 2026–2028; eigener bewusst auszuwählender Geltungsbereich `US-FED` für Bundesbedienstete mit Montag–Freitag-Woche. Tatsächliche Ersatztermine einschließlich 03.07.2026 und 31.12.2027. Keine behauptete vollständige Abdeckung aller Bundesstaaten oder Schulen. |
| Vereinigtes Königreich | England, Wales, Schottland, Nordirland separat; amtliche GOV.UK-Termine 2026–2028 einschließlich Ersatz- und Sonderfeiertagen. Bei „Alle“ werden betroffene Landesteile angezeigt. |
| Russland | Föderale Feiertage 2026/2027 einschließlich 8. Januar und angeordneter Ersatz-/Übertragungstage. Der Arbeitssamstag 20.02.2027 wird als Modellgrenze erklärt, nicht als Feiertag ausgegeben. |
| Türkei | 2026/2027 jeweils 14 volle und drei halbe Feiertagszeilen; amtliche religiöse Termine. Sechs veröffentlichte MEB-Ferienabschnitte über beide Jahre und ein Unterrichtsende-Marker, ohne erfundene ganze Schuljahresabdeckung. |
| Weitere 23 | Andorra, Albanien, Bulgarien, Belarus, Estland, Kroatien, Ungarn, Irland, Litauen, Lettland, Monaco, Moldau, Malta, Mexiko, Portugal, Rumänien, Serbien, Schweden, Slowenien, Slowakei, San Marino, Vatikanstadt, Südafrika. |

Die Daten für die vier neuen amtlichen Kalender umfassen **194 Quellzeilen**:
US 33, GB 82, RU 38, TR 41. GB-Quellzeilen enthalten gemeinsame England-/Wales-
Gebiete; sie sind nicht mit der Summe sämtlicher Regionsansichten gleichzusetzen.
Namen, Datumsgrenzen, Halbtage, Kommentare, Schulmarker und Gebietsidentitäten
bleiben über alle vier nativen Adapter und den gemeinsamen Kalenderweg erhalten.

[Ausführlicher Quellen- und Verhaltensvertrag](COUNTRY-SOURCES.md) ·
[vollständige Länder-/Sprachinventur](sources/country-matrix/calendar-country-matrix.md) ·
[beobachtete OpenHolidays-Abdeckung](sources/country-matrix/openholidays36-availability.md).

## Patch und Integration

- Basis: `4c93c2fd9d12807fe896c8e3657570bf19dfece7` — der bereits von Codex übernommene vorige Handoff.
- [Produktpatch](product-country-expansion-860.patch): **96 Dateien**,
  SHA-256 `08280321b5906f19157a8a08068636747b59aaf870a3195c5c96d9f8042922b5`.
- [Dateibindung](product-source-manifest.json): jede resultierende Produktdatei
  hat einen eigenen SHA-256.
- Der Patch wurde auf dieser Basis angewandt; **alle 96 Ergebnisdateien sind
  bytegleich zum geprüften Kandidaten**. Die sechs aktuellen Basis-/Hoständerungen
  einschließlich der korrigierten Anfragejahr-Fixtures bleiben erhalten.
- Auch auf dem inzwischen aktuellen `main`-Stand `bb676cc24b39f77770414dafa985431e74cb31f0`
  wurde der unveränderte Patch sauber angewandt: alle 96 Ergebnisdateien bleiben
  bytegleich zu den CI-geprüften Quellen; die sechs unabhängigen SSHFS-/Arbeitsstand-
  Änderungen bleiben erhalten. [Nachweis](evidence/current-main-application.json).
- Dieser Reviewzweig liefert Patch, Quellen und Prüfer. Produkt-main wird dadurch
  nicht geändert; es werden keine Pakete oder Gerätefreigaben veröffentlicht.
- Kein neues Issue. Integration und offene Grenzen bleiben in #860.

Die vier amtlich belegten Länderkalender sind vom bisherigen Onlineadapter
getrennt. Eine Anfrage für ein noch nicht veröffentlichtes Jahr erzeugt keine
Ersatzdaten und keine Löschbefugnis. Die App nennt Quelle und verfügbare Jahre.

## Geprüfte Anzeige und Länderzuordnung

- UI-Sprache und Kalenderland sind unabhängig. Alle 20 UI-Sprachen bleiben
  unterstützt, alle neuen Erklärungstexte sind in den 19 Übersetzungen enthalten.
- Native Ersteinrichtung und Kalenderauswahl enthalten dieselben 39 Länder.
  Länderanzeigen folgen der UI-Sprache; amtliche Namen nutzen die tatsächlich
  verfügbaren Sprachfelder mit Englisch-/Quelltextfallback.
- Fehlende Browser-Sprachdaten, fehlende Intl-Schnittstelle und Fehler beim
  Ländernamenformatierer fallen auf den vorhandenen übersetzten PO-Katalog zurück.
  Zehn zusätzliche Fälle reproduzieren und prüfen diese Ausweichwege.
- Adressregionen werden nicht zu erfundenen Kalenderregionen. Insbesondere erteilt
  eine Adresse keine Zustimmung zum US-Bundesbedienstetenkalender.
- Bereits importierte örtliche Schulferien bleiben für US/GB/RU sichtbar und
  schaltbar. „Importierte Schulferien anzeigen“ ist von einem automatischen Abruf
  nicht vorhandener nationaler Schulferien getrennt.
- GB-Gesamtansichten qualifizieren nur schottische bzw. nordirische Feiertage mit
  dem betroffenen Gebiet. Persönliche Daten und andere Kalender bleiben erhalten.
- Türkische halbe Feiertage werden nicht als volle freie Arbeitstage gezählt.
  Zwei gleichzeitige Feste und Überschneidungen mit echten Ferien bleiben sichtbar.
- Speichern/Wiederöffnen, Monats-/Wochen-/Jahresansicht, Terminübersicht, Druck,
  ODS und die Feiertagsprojektion für Arbeitszeiten sind in den Tests enthalten.

## Bestandene Prüfungen am endgültigen Patch

**Alle vier Jobs des [CI-Laufs 46252519616](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46252519616)
sind erfolgreich.** Geprüfter Reviewcommit:
`5d36ad7df6dbe62b367d369b27522f0602acecfe`.
Jeder Job hat genau denselben Patch angewandt; alle **96 Ergebnisdateien** stimmen
mit dem Produktmanifest überein. Alle vier heruntergeladenen Prüfarbeitsarchive
wurden gegen den jeweiligen von GitHub gelieferten SHA-256 geprüft.

[Zusammenfassung und exakte Bindungen](evidence/native-ci-summary.json) ·
[vollständige native Protokolle](evidence/native-ci) ·
[302 veröffentlichte Quelldokumente und Reviewdateien bytegleich zurückgelesen](evidence/published-patch-readback.json).

| Bereich | Ergebnis |
|---|---:|
| Ganze Linux-/Windows-Desktopskripte mit 20 echten Python-Adapterantworten | **182/182** |
| Bestehende Desktopfälle: Cache, Semantik, MCP und Abdeckungsvertrag | **346/346** |
| Gemeinsame Ersteinrichtung einschließlich 20 Sprachen | **110/110** |
| Neue Länder-/PO-/Web-/Native-/gettext-Prüfung | **178/178** |
| Tatsächlicher Python-Dienst einschließlich 22 neuer Katalog-/Packaging-Fälle | **66/66** |
| Tatsächliche C#-Bridge und Parser: Abrufabdeckung + Schulgruppen | **64/64 + 90/90** |
| Tatsächlicher Tablet-Kotlin-Dienst mit JUnit | **42/42** |
| Tatsächlicher macOS-Swift-Dienst mit XCTest | **32 bestanden, 1 ausdrücklich übersprungener Live-HTTP-Test** |
| Windows-Ersteinrichtung | State, Zustimmung, Speicherung, 20 Sprachen und Offline-Provider ausgeführt; Form und GUI-Assertions erfolgreich kompiliert |
| GOV.UK-/OPM-Quellmanifeste | **379** Prüfungen |
| RU/TR-Quellmanifeste | **440** Prüfungen |
| Länderinventur und Integrität der 166 API-Antworten | **374/374** |
| Kanonischer Katalog → vier generierte Konstanten | bytegleich, 194 Zeilen |

Die neue Länderanzeige enthält zehn gezielte Ausweichfälle für fehlende
Browser-Sprachdaten bzw. eine fehlende oder fehlerhafte `Intl.DisplayNames`-
Implementierung. Vor der Korrektur schlugen acht davon fehl; anschließend sind
alle zehn mit tatsächlich geladenen deutschen Katalogen erfolgreich.
[Vorher-/Nachher-Nachweis](evidence/country-name-fallback-regression.json).

Die anfänglichen CI-Fehler sind nachvollziehbar dokumentiert: fehlendes `msgfmt`
im Runner und zwei unvollständige Definitionen des separaten WinForms-Testhosts.
Der Host kennt nun die tatsächlichen Signaturen von `CountryFlags.Image` und
`ShellLauncher.OpenWebUri`; die Produktform wurde für diese Hostfehler nicht
geändert. Fehlerausgaben sind vollständig im Artefakt erfasst und auf tatsächliche
Compilerfehler begrenzt. [Diagnose und Korrektur](evidence/ci-initial-diagnostics.json).

Der Windows-Host verwendet PowerShell 7.6.10/Roslyn mit WindowsDesktop-Referenzen
8.0.34. Die tatsächlichen Einrichtungszustände und Providerfälle wurden ausgeführt;
die grafische Form wurde kompiliert. Kotlin lief auf der JVM. Diese Prüfungen sind
keine installierte GUI-, Paket- oder Geräteabnahme. Der einzige Swift-Skip ist der
bestehende, ausdrücklich zuschaltbare Live-Netztest; sämtliche kontrollierten
HolidayService-Testmethoden wurden ausgeführt.

## Verbleibende fachliche Grenzen

Eine verfügbare Oberflächensprache ist keine Vollständigkeitszusage für alle
Länder, in denen sie gesprochen wird. Das Audit führt **249 Länder/Gebiete**,
36 OpenHolidays-Länder und die tatsächlich gemeldeten 204 Nager-v4-Codes getrennt.
Brasilien liefert für 2026/2027 keine OpenHolidays-Daten und wird nicht still
freigeschaltet. Weitere Kandidaten wie Kanada, Australien, Neuseeland,
Dänemark, Norwegen, Indien, China, Japan, Ukraine und arabischsprachige Länder
bleiben in der Quellenmatrix mit ihren tatsächlichen Grenzen aufgeführt; dieser
Patch behauptet für sie keine geprüfte Kalenderanbindung.

Die geprüfte Nager-Community-v4-Schnittstelle allein genügt für die ausdrücklich
angefragten vier Länder nicht: Ersatztermine fehlen, RU lässt Feiertage und
Übertragungen weg, TR enthält abweichende vorläufige religiöse Daten und keine
Halbtage. Deshalb werden ihre Antworten als Gegenbelege dokumentiert, nicht als
Vollständigkeitsnachweis benutzt.

US/GB/RU-Schulferien benötigen eine konkrete örtliche bzw. schulische Quelle.
TR-Ferien sind positive veröffentlichte Perioden, keine vollständigen Kalenderjahre.
Zusätzliche regionale Feiertage und besondere Arbeitgeberpläne sind nicht durch
nationale Quellen abgedeckt. Russlands Arbeitssamstag muss im bestehenden
Arbeitszeitmodell gesondert berücksichtigt werden; die Oberfläche sagt das offen.
Installierte Oberflächen und physische Geräte bleiben von Compiler-/Hosttests
getrennt. Die feste amtliche Datenbasis muss für weitere Jahre mit neuen
Quellbelegen aktualisiert werden.

## Offline nachvollziehen

```bash
python3 sources/us-gb/build_verified_manifests.py
python3 sources/ru-tr/build_official_manifests.py
python3 sources/country-matrix/verify_registry.py
python3 verification/assemble_official_catalog.py \
  --us-gb-dir sources/us-gb/canonical --ru-tr-dir sources/ru-tr \
  --output /tmp/holiday-official-catalog.json
```

Die letzte Datei muss der Produktdatei `contracts/holiday-official-catalog.json`
entsprechen. Das Quellenpaket enthält die ursprünglichen Antworten, die
russischen Dokumentbilder, Hashes und die konservativen Jahresgrenzen. Es führt
keine Onlineabfrage aus.
