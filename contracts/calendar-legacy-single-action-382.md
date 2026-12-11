# Zeitgenaue Einzelaktion für alte Terminserien – Refs #382

## Ergebnis und Umfang

Linux- und Windows-Desktop erlauben **Nur dieses Vorkommen löschen** jetzt
auch für eindeutig projizierte, strukturierte Altserien mit zusätzlichen
Uhrzeiten. Bei 09:00 und 15:00 am selben Tag entfernt eine Auswahl von 15:00
ausschließlich diesen Start. Master, UID, Wiederholungsregel und andere
Vorkommen bleiben erhalten. Die Aktion erzeugt keinen Serien-Löschtombstone.

Ausgangsbasis war `5e26fde491e6b5efdcd1f961379e42376b857628` vom 11.12.2026.
Der bisher separat übergebene Projektionspatch aus
`396a64c432b90168a4736e106046a8eb7b87d913` ist in diese Produktänderung integriert;
er darf nicht zusätzlich angewendet werden. Die Übernahme auf den nachfolgenden
main-Stand `b3433b56b92e27cc1161ee774f5dcea50110aadc` betrifft ausschließlich
unabhängige Tablet-Dateien; die hier geprüften Desktop-Eingaben bleiben gleich.

Der Umfang umfasst ausführbare Desktop-, Python- und C#-Quellen sowie regulär
eingebundene Regressionstests. Er beinhaltet weder installierbare Pakete noch
eine Abnahme persönlicher Kalender oder einer tatsächlichen Providergegenstelle.

## Auswahl, Mutation und Rücknahme

Ein privater `WeakMap`-Beleg bindet die gewählte Projektion an das tatsächliche
Masterobjekt, seinen unveränderten Stand, die eigene Zeitzone und den genauen
Start mit seinem projizierten Ende. Der Beleg wird beim Öffnen auf den internen
Dialogschnappschuss übertragen; er wird weder gespeichert noch aus importierten
Feldern übernommen. Kopierte oder erfundene Vorkommen, ein direkt geöffneter
Master und Belege aus einem vorherigen Buch erteilen keine neue Einzelaktion.
Ein veralteter Dialog ändert keine Daten.

Die gespeicherte Ausnahme lautet beispielsweise:

```json
{"datum":"2026-12-08","zeit":"15:00"}
```

Sie wird in `icsAusnahmeTermine` aufgenommen. `15:00` und `15:00:00` bezeichnen
denselben Start; eine bereits vorhandene Ausnahme `15:00:01` bleibt unabhängig.
Datumsausnahmen behalten ihre bestehende Bedeutung für den ganzen Tag. Die
Obergrenze von 256 strukturierten Ausnahmen bleibt unverändert. Bestätigung und
Papierkorbname zeigen das ausgewählte Startdatum mit Uhrzeit.

Vor der Mutation werden der Serienstand, die Ausnahme und ein optionaler
Ersatztermin geprüft. Der Papierkorb erhält den vorherigen Master und eine
eigene Kopie des Ausnahmebelegs mit dem damaligen Zeitzonenkontext. Der
Ersatzeintrag bleibt ein einmaliger Termin mit eigener ID/UID; die Serie wird
nicht verschoben.

Beim Wiederherstellen muss die Ausnahme genau einmal im aktuellen Master und
noch nicht im archivierten Ausgangszustand vorliegen. Der Archivbeleg muss zum
vorhandenen Papierkorbeintrag und zur ursprünglichen Serie passen. Entfernt wird
nur diese Ausnahme. Andere Ausnahmen und spätere Titeländerungen bleiben erhalten.
Ein bearbeiteter, fehlender oder bereits synchronisierter Ersatz verhindert
weiterhin die gekoppelte Rücknahme. Bei deaktiviertem Papierkorb bleibt die
bisherige ausdrückliche Bestätigung der endgültigen Löschung erhalten.

Für den **neuen präzisen Legacy-Rückweg** werden zusätzlich Quellenbindungen,
Provider-Mappingmetadaten und Zeitzonen verglichen. Auch eine inzwischen
veränderte Providerquittung kann diesen Rückweg konservativ anhalten; eine
beliebige native Rücktransaktion ist nicht bewiesen. Bestehende einfache
Datums-/ICS-Rücknahmen behalten ihren bisherigen Vergleich: Ein allein geändertes
ETag derselben Quelle blockiert den bisherigen Datums-Restore nicht.

## Projektion und native Verwendung

Die genaue Ausnahme wirkt im Basisindex und in späteren Wiederholungen.
Zusatztermine über Mitternacht bleiben auch am Folgetag auswählbar; die
Einzelaktion verwendet weiterhin den ursprünglichen Starttag. Ein gewöhnlicher
Zusatz am Nachmittag erscheint nicht versehentlich am Folgetag. Die Dauer
verschobener Uhrzeiten wird in der eigenen Organizer-Zeitzone berechnet und
hängt nicht mehr von der Systemzeitzone des WebViews ab.

Der Basisindex teilt ein belegtes Projektionsobjekt über alle Tage desselben
mehrtägigen Termins. Zusatzprojektionen einer Abfrage teilen den Quellschnappschuss.
Dadurch wird eine lange Terminnotiz nicht für jeden Kalendertag erneut gehalten.

Linux berücksichtigt strukturierte Zusatzzeiten und genaue Ausnahmen jetzt auch
im Erinnerungsweg, beim nächsten Weckzeitpunkt und beim Export. Zusätzliche
Uhrzeiten besitzen unabhängige Erinnerungskennungen; bestehende reguläre
Kennungen bleiben erhalten. Der Export schreibt die strukturierten `RDATE`- und
`EXDATE`-Werte einschließlich Sekunden und eigenem Zeitzonenkontext. Windows
verarbeitet die beiden unterstützten Zeitformen ebenfalls nativ.

Die dazugehörigen Export-/Importprüfungen decken auch die Serienbedeutung ab:
Monatsenden ab dem 29./30./31., den 29. Februar, ordinale Monatsregeln mit
Intervall sowie einen Zusatz ohne ausdrücklich gespeicherte Uhrzeit. Eine leere
Zusatzzeit übernimmt die Hauptzeit; Ganztag behält `DATE`-Semantik. Eine präzise
Uhrzeitausnahme entfernt keinen Ganztagstermin.

## Tatsächlich ausgeführte Prüfungen

| Prüfung | Ergebnis |
| --- | ---: |
| Neue vollständige JSDOM-Bedienprüfung, tatsächliche Linux-/Windows-Webquellen | 96/96 Fälle |
| Bestehende Einzel-Löschprüfung | 26/26 Fälle |
| Bestehende Ersatzterminprüfung | 28/28 Fälle |
| Bestehende Desktop-Zustandsregressionen | Windows 61/61, Linux 57/57 |
| Neue native Python-Fälle und bestehende Wiederholungs-/Wecker-/Import-/Thunderbird-Gegenfälle, gemeinsamer finaler Lauf | 184/184 Tests (25 neu, 159 bestehend) |
| Kompilierte C#-Reminder-Gruppen einschließlich neuer #382-Gruppe | 7/7 Gruppen |
| Kompilierte C#-ICS-/VCF-/LDIF-/Claws-/Lotus-/Thunderbird-Gruppe | 1/1 Gruppe |
| Zusatzdauer in eigener Berlin-Zone bei Host-TZ UTC und Europe/Berlin | jeweils 4/4 Fälle |

Die ursprüngliche Bedien-Baseline mit bereits angewendetem Projektionspatch,
aber noch fehlender Einzelaktion, bestand 14/66 Fälle. Die 52 damaligen
Fehler betrafen die fehlende Einzelaktion. Diese ursprünglichen 66 Fälle
bestanden nach der Implementierung vollständig; weitere Randfälle erweitern
die jetzige vollständige Prüfung auf 96 Fälle.

Die neue Bedienprüfung enthält unter anderem echte Speicherung über den
nativen Nachrichtenkanal der Testumgebung und ein erneutes `App.init`, selektive
Rücknahme mehrerer Ausnahmen, Abbruch, Schreibschutz, veraltete/fremde Auswahl,
komplexe oder rohe Mischzustände, Kapazitätsgrenze, Quellen- und Zeitzonenwechsel,
Mitternacht sowie tatsächliche DST-Lücken/-Dopplungen in den gebundenen
Zeitzonendaten. Die native Python-/C#-Prüfung führt tatsächliche Exporter,
Importer und Erinnerungsberechnungen aus, einschließlich gespeicherter
Erinnerungsdaten und erneutem Laden.

Node 24.24.0 mit vorhandener JSDOM-Abhängigkeit, Python 3.12.16 und das vorhandene
portable `CoreTests.csproj` mit .NET SDK 8.0.428 wurden auf dem Linux-Prüfhost
ausgeführt. Das C#-Projekt kompiliert die tatsächlichen Windows-Kernquellen.
Es ist kein Start einer installierten Windows-Anwendung. Die generierten
Zeitzonen- und benötigten Sprachdateien wurden aus den vorhandenen Quellrezepten
erstellt. Eine Warnung des vorhandenen anyio-Pytest-Plugins betrifft dessen
künftige pytest-API; kein Produkttest schlug deshalb fehl.

Die [Prüfprotokolle](../pruefnachweise/382-legacy-single-action/summary.json)
enthalten Quellprüfsummen und die Ergebnisse. In den archivierten Protokollen
sind lediglich lokale Hostpfade gekürzt. `git diff --check`, JavaScript-
Syntaxprüfung und Shell-Syntaxprüfung des ergänzten Prüflaufs sind bestanden.
Der unabhängige Quellreview meldet keine verbleibenden konkreten Blocker.

## Wiederholbare Kommandos

Die vorhandenen JSDOM-/Python-Abhängigkeiten sowie generierten Web-Zeitzonen-
und Sprachdateien werden vorausgesetzt. Vom Repository-Hauptverzeichnis:

```sh
node magnolie-organizer/pruefungen/appointment-legacy-occurrence.cjs
node magnolie-organizer/pruefungen/appointment-occurrence-delete.cjs
node magnolie-organizer/pruefungen/appointment-replacement.cjs
node magnolie-organizer-windows/tests/desktop-state-regressions.js
python -m pytest -q magnolie-organizer/pruefungen/test_legacy_time_exceptions.py magnolie-organizer/pruefungen/test_naechster_weckzeitpunkt.py magnolie-organizer/pruefungen/test_native_recurrence_regressions.py magnolie-organizer/pruefungen/test_native_import_regressions.py magnolie-organizer/pruefungen/test_thunderbird_schema23.py
```

Im Verzeichnis `magnolie-organizer-windows`, nach dem üblichen gesperrten Restore:

```sh
dotnet run --project tests/CoreTests.csproj -c Release --no-restore -- "Reminder /"
dotnet tests/bin/Release/net8.0/CoreTests.dll "ICS / VCF / LDIF"
```

Die neue Webprüfung ist im regulären Windows-Testrunner eingetragen und prüft
beide Desktopquellen. Die Python-Prüfung ist zusätzlich in den vorhandenen
Linux-Release-Prüflauf aufgenommen; die neue C#-Gruppe läuft im bestehenden
CoreTests-Runner.

## Offene Grenzen von #382

Die ursprüngliche native Quelle/Version/Plattform des Nutzerfalls ist weiterhin
nicht bekannt. Installierte Paketbedienung, konkrete Provider-Schreibrechte,
separate `RECURRENCE-ID`-Overrides und tatsächlicher Provider-Readback bleiben
gesondert abzunehmen. macOS und Android-Tablet wurden in diesem Desktop-Umfang
nicht geändert oder als nativ geprüft ausgewiesen.

Schreibgeschützte Quellen, komplex markierte Legacy-Daten, fehlende echte
Projektionsbelege, problematische Roh-/Legacy-Mischzustände und nicht eindeutige
Ortszeiten erhalten keine neue Einzelaktion. Die geprüften widersprüchlichen
Papierkorbbelege werden zurückgewiesen; eine beliebig konsistent umgeschriebene
gesamte Historie wird damit nicht kryptografisch nachgewiesen. #382 bleibt für
die konkrete native Provider-/Paketabnahme offen.
