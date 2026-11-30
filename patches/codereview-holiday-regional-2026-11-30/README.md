# #860 – regionale Kalender, Ferien und eigenständige Festtagswasserzeichen

Stand: **30. November 2026**, Fortsetzung des Chats „Ferien Feiertage Prüfen“.
Dieses Paket wird im bestehenden Vorgang #860 geprüft. Es ist ein kumulativer
Produktpatch gegen `8b319a8fa90a59f3124554b5275a3b340b1cdc62`; es ersetzt für diese
Prüfung den globalen Patch vom 29. November. **Die beiden Patches nicht nacheinander
anwenden.** Produkt-main und Releases werden durch diesen Review nicht geändert.
Die zulässige Lieferung liegt auf `review/holiday-regional-860-20261130`.
Die früheren Zwischenfassungen und ihre tatsächlichen CI-Ergebnisse bleiben
auf dem bisherigen Reviewzweig als Historie erhalten.

## Konkreter Umfang

| Bereich | Nachweisbarer Stand dieser Fassung |
| --- | --- |
| Länder und Oberfläche | 71 Länder, 20 vorhandene UI-Sprachen; die Sprache wählt kein Land und keine Region |
| Auswahl | 1.100 konkrete Regions-/Kalenderbereiche, darunter 794 erstmals eingebundene Originalcodes für IT/ES/PT/RO/SI/SK |
| Amtliche Teilkalender | 36 Profile, 237 Bereiche und 3.028 datierte Zeilen; +146 Bereiche und +1.721 Zeilen gegenüber dem globalen Patch |
| Neue Schulquellen | 33 DK/NO/GB-, 102 CA/AU/US- und 11 asiatische/arabische Bereichswahlen; NZ wird um veröffentlichte 2028-Fakten ergänzt |
| Osterwasserzeichen | 18 ausdrückliche Regeln für 17 Länder, westliche/orthodoxe Termine 2026–2028, tatsächliche Regionalzuordnung |
| Advent | Vier zusätzliche getrennte Länderregeln (DK/NO/SE/LU), bestehende DE-/AT-Regel bleibt erhalten |
| Weihnachten | Die bestehende Datei mit 98 Regeln bleibt bytegleich |
| Vollständigkeit | Weiter offen: keine dieser Zahlen bescheinigt alle Regionen, Schulen, Jahre oder Bräuche |

„Region“ kann hier eine Verwaltungsregion, ein Schulträger, eine konkrete Schule,
eine Schülergruppe oder ein ausdrücklicher Beschäftigungskalender sein. Zum
Beispiel steht eine kanadische Einzelschule nicht für ihre gesamte Provinz.
Die 1.721 zusätzlichen Zeilen enthalten zwölf ausdrücklich kompatible Kopien
bereits belegter ACT-/Tasmanien-Ferien; sie sind keine zwölf neuen Quellenfakten.

### Land → passende Auswahl

Ein Länderwechsel löscht einen veralteten Regionswert. Das Auswahlfeld zeigt nur
Bereiche des gewählten Landes. Die sechs neuen Online-Registries übernehmen
die wirklichen Providerhierarchien; ein ähnlicher Codepräfix erfindet keine
Zugehörigkeit. Belegte Elterntermine gelten nach unten, örtliche Feste nicht
nach oben oder für Geschwisterregionen. Alternative Schultypen/-träger werden
nicht mit „Alle Regionen“ vereinigt.

Die unabhängige Prüfung fand einen zusätzlichen Exportfehler: Ein Elternfeiertag
war in einer gewählten Unterregion sichtbar, wurde aber im nativen ODS-Filter
verworfen. Die Projektion ergänzt jetzt ausschließlich den tatsächlich gewählten
und belegten Nachfahren. Die gespeicherten Originalzeilen bleiben unverändert.
Dafür werden echte Desktop-Ausgaben bis zu tatsächlichen ODS-Archiven geprüft.

### Feiertage, Schulferien und Motive

`Public`, `Bank`, `Optional`, `Observance`, `School`, Unterrichtsbeginn und
Unterrichtsende behalten ihre Bedeutung. Insbesondere werden portugiesische
kommunale `Optional`-Zeilen nicht zu gesetzlichen Feiertagen. 31 belegte
`School/PartDay`-Einträge behalten frühe Schulschlüsse als Information; unbekannte
Uhrzeiten oder ganze/halbe Sollabzüge werden nicht erfunden.

Kulturelle Regeln lesen keine Online-Feiertagsnamen oder Providerarten. Advent
funktioniert ohne Feiertagsdatensatz; ein Kalenderdatensatz allein erzeugt kein
Motiv. Derselbe Osterbrauch verwendet auch bei anderem Festdatum dieselbe
Identität und Vektorform. Am 24. Dezember 2028 werden ein berechtigter vierter
Advent und Heiligabend gemeinsam erhalten. Motive erzeugen keinen Arbeitszeitabzug.

## Quellen und Prüfbarkeit

- `sources/openholidays`: 142 erhaltene Originalantworten unter ODbL, sechs
  unabhängig rekonstruierte Gebietsbäume, fünf eng belegte Namenskorrekturen,
  Verfügbarkeitsinventur; 32 weitere Originalantworten sind Produktfixtures.
- `sources/nordic-british`: 446 zusätzliche Datumsfakten für DK/NO/GB, genaue
  Träger- und Schultypgrenzen, separate positive/negative Quellenfälle.
- `sources/asia-arabic`: 31 zusätzliche Schulintervalle und elf konkrete Bereiche
  in neun Profilen; getrennte Recherche-/Fortsetzungsdisposition für 29 Profile.
- `sources/anglophone`: 1.232 neue Fakten und zwölf kompatible vorhandene Kopien;
  51 zusätzliche Quellen und 103 konkrete offene Monitoringdatensätze.
- `sources/easter-regions`: eigenständige Datums-/Kulturregeln, 34 aktive
  Quellbindungen sowie offene kulturelle Abdeckung aller 71 Länder.

Die öffentlichen Quellenprüfer prüfen Fakten, Typen, Grenzen, Zuordnungen,
gezielte negative Mutationen und bytegleichen Neuaufbau. Nicht veröffentlichte
fremde Originalseiten/PDFs bleiben von einer erneuten Rohbyteprüfung in öffentlicher
CI getrennt; die vor Ort ausgeführten Quellprüfungen sind ausdrücklich dokumentiert.
Der Integrationsprüfer rekonstruiert den unveränderten globalen Ausgangskatalog,
integriert die drei disjunkten Shards und materialisiert ausschließlich die
ausdrücklich benannten Public-Elternzeilen. Er erbt keine Ferien oder Coveragejahre.

## Monitoring bleibt offen

Der Nutzerauftrag, bis zur Vollständigkeit und mehrfachen Prüfung weiterzuführen,
ist in der bestehenden stündlichen Automation **„Magnolie-Code weiter prüfen“**,
in #860 und im dauerhaften Wiederaufsetzpunkt aufgenommen.
`coverage-inventory.json` bindet jeden der 71 Länderstände an die tatsächlichen
Produktdaten. Ein grüner CI-Lauf schließt diese Bestandsliste nicht.

Besonders zu beachten: Portugals Klassenstufen haben unterschiedliche
Sommerferien, derzeit aber nur eine Ortsauswahl. Der polnische Schulabruf bleibt
für 2026/2027 gesperrt; die getrennte PL-/CZ-Providerarbeit ist zu koordinieren.
Ungeprüfte Folgejahre, unzugängliche Quellen und noch nicht veröffentlichte
Zeiträume werden nicht gleichgesetzt. Fehlende Daten bedeuten nicht „keine Ferien“.

**Offen bleiben** vollständige Träger-/Regions-/Klassenstufenabdeckung, weitere
Quellenjahre und Bräuche, installierte GUI-/Geräteabnahme und spätere Produktübernahme.
Ein Testnachweis einer endlichen Fassung ersetzt keine dieser Abnahmen.

## Anwendung und Prüfstand

Die 174 Produktdateien werden als drei vollständige, geordnete Teilpatches
geliefert. Jede Datei bleibt unter 4 MiB. Ihre unveränderte Verkettung hat den
SHA-256 `8ba24948fc37f95989c742a4d43c7af5ac1074ceb72eaf411268488ea1fc8f2d`.
`product-source-manifest.json` bindet Größen, Teilhashes, Gesamthash und alle
resultierenden Produktdateien. Der Materialisierer prüft diese Bindungen und
erzeugt den Gesamtpatch ausschließlich als lokale Arbeitsdatei:

```bash
python3 patches/codereview-holiday-regional-2026-11-30/verification/materialize-patch.py \
  --manifest patches/codereview-holiday-regional-2026-11-30/product-source-manifest.json \
  --output patches/codereview-holiday-regional-2026-11-30/product-regional-expansion-860.patch
git apply --check patches/codereview-holiday-regional-2026-11-30/product-regional-expansion-860.patch
git apply patches/codereview-holiday-regional-2026-11-30/product-regional-expansion-860.patch
```

Diese Befehle gehören in einen passenden Prüf-Checkout der genannten Produktbasis.
Die [Ablagekorrektur](proof/STORAGE-CORRECTION.md) erklärt den Wechsel von der
zu großen einzelnen Git-Datei zu den Teilpatches sowie die direkte Ablage aller
142 ursprünglichen Providerantworten als JSON-Dateien. Die Repository-Regeln
und ihr Prüfprogramm bleiben dabei unverändert.

Der Workflow `.github/workflows/holiday-regional-860.yml` wendet nur diesen
kumulativen Patch in einem wegwerfbaren Review-Checkout an. Alle vier Jobs
binden dessen SHA-256 und sämtliche angewendeten Quelldateien an
`product-source-manifest.json`. Python/C#, Swift, Kotlin/JVM und Windows-Setup
werden tatsächlich ausgeführt; der vollständige bestehende Handbuchschritt
bleibt erhalten. Der endgültige Laufstand, konkrete Commit-/Patchbindung und
Grenzen stehen in `proof/VERIFICATION.md`.

**Abschließende automatisierte Prüfung bestanden:**
[Kalenderlauf 46360249053](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46360249053)
mit vier erfolgreichen Jobs und
[Repository-Prüfung 46360249036](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46360249036)
mit beiden erfolgreichen Jobs auf Reviewcommit
`ce1427f4264d6eb5e363526cfcf69b04c569cb6a`. Alle vier Kalenderjobs haben die
Teilpatches tatsächlich zu denselben Gesamtbytes rekonstruiert und sämtliche
174 angewendeten Produktdateien geprüft. Beide nativen ODS-Exporter haben
jeweils 20 tatsächliche Archive erfolgreich geprüft.

Der vorherige Kalenderlauf 46357786627 bestand bereits mit demselben
174-Dateien-Produktstand. Frühere Fehler und die Ablagekorrektur bleiben mit
ihren ursprünglichen Belegen dokumentiert. Die vollständige Abdeckung aller
71 Länder, weitere Regionen/Jahre/Bräuche sowie installierte GUI-/Geräteabnahme
und Produktübernahme bleiben ausdrücklich offen.
