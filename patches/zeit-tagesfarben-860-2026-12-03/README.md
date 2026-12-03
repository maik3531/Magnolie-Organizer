# Tageskennzeichnung in der Zeiterfassung · #860

Ein Sonntag erhält einen beigen Hintergrund (`#f4efe5`), ein im gewählten Gebiet geltender Feiertag einen hellgrünen (`#e8f0eb`). Ist beides der Fall, erscheint der Sonntag auf dem grünen Hintergrund weiterhin als solcher. Maßgeblich ist das lokale Datum der erfassten Arbeitszeit. Die Bezeichnung der Tätigkeit ist frei.

## Patch anwenden

[tagesfarben.patch](tagesfarben.patch) umfasst zwölf Produkt- und Testdateien für den Organizer auf Linux und Windows sowie für Magnolie Notes. Basis ist `6a6af8655c53d219de5fa790650192274908065e`. SHA-256 des Patches ist `32e5b907ccd6dcf862c268eb61a3f1f9f97a8deb5b8b1acbd4b04c1e91015ce6`. Auf dem Basisstand wurden das Anwenden, die Übereinstimmung aller zwölf Zieldateien und die vollständige Rücknahme bytegenau geprüft.

```sh
git apply --check /pfad/zu/tagesfarben.patch
git apply /pfad/zu/tagesfarben.patch
```

## Verhalten

- Im Desktop-Erfassungsdialog erhalten Beginn und Ende jeweils die Farbe ihres eigenen Datums. Beim Ändern des Datums oder der Dauer folgt die Anzeige dem angezeigten Tag. Der Monatsverlauf, die Tagesauswahl und das Datumsfeld im Drucknachweis machen Sonntage und regionale Feiertage ebenfalls kenntlich. Im Druck stehen der Feiertagsname und bei einem Sonntag das fett gesetzte Datum.
- In Notes zeigen die laufende Buchung, die Historie und die Monatsauswahl die Tagesfarbe. Bei einem Sonntagsfeiertag erscheinen Wochentag und Feiertagsname gemeinsam. Der Monatsdruck verwendet dieselbe Kalenderauswahl.
- Für einen Eintrag über Mitternacht verwendet der bestehende Monatsnachweis das lokale Startdatum in der gespeicherten Zeitzone. Beginn, Ende, Pausen und Summen bleiben Werte der ursprünglichen Buchung. Die vorhandene Feiertagsauswahl gilt weiterhin.
- Die ODS-Tabelle kennzeichnet das Datum bereits. Die macOS- und Android-Tablet-Betas übernehmen die gemeinsame Linux-Weboberfläche beim Build. Die Prüfung der Desktop-Oberflächen lief auf den Linux- und Windows-Quellen.

## Nachweise

**Desktop.** Die UI-Prüfung läuft gegen die vollständigen ausgelieferten Weboberflächen mit JSDOM 26.1.0. Sie reproduzierte die fehlende Doppelkennzeichnung vor der Änderung und prüfte nach der Änderung die berechneten Hintergrundfarben im Editor, Verlauf, in der Tagesauswahl und im Druckdokument. Beide Desktop-Ausgaben bestanden. Die separate Kernparitätsprüfung `time-tracking-core.js` scheitert auch auf der unveränderten Basis am Vergleich plattformspezifischer Kalenderalarmfunktionen.

```sh
node magnolie-organizer-windows/tests/time-tracking-ui.js
```

**Tabellenexport.** Der bestehende Linux-Writer erzeugte aus den Nutzdaten beider Desktop-Oberflächen 48 ODS-Dateien. 180 Tageszeilen wurden auf Datum, Farbe und Zeitwerte geprüft. Im tatsächlich von LibreOffice Calc erzeugten Januar-Ausdruck war „So, 04.01.2026“ als Feiertag grün und „So, 18.01.2026“ beige. Das Blatt ergab 16:30 Stunden brutto, 45 Minuten Pause und 15:45 Stunden netto. Der Windows-Writer entspricht bytegenau der Fassung aus dem früheren erfolgreichen Windows-Test mit 20 Ausgaben. [Archivprüfung](ods/results.json) · [Prüfung der PDF](ods/print-results.json) · [Windows-Lauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47100977336/job/144234336834)

Die Archivprobe nutzt den unveränderten Produktstand und ein neues Ausgabeverzeichnis. Der PDF-Test liest mit PyMuPDF sowohl die sichtbaren Datumsangaben als auch die tatsächlichen Hintergrundfüllungen.

```sh
python3 -B ods/verify_ods.py /pfad/zum/basis-checkout /neues/ausgabeverzeichnis
soffice --headless --convert-to pdf --outdir /pfad/zur/pdf /neues/ausgabeverzeichnis/case-18.ods
python3 ods/verify_print.py /pfad/zur/pdf/case-18.pdf
```

**Magnolie Notes.** Beide JUnit-Tests für die Tagesanzeige bestanden auf der JVM. Kotlin und Compose-Compiler 2.4.21 kompilierten sieben echte Produktdateien sowie die originale Testdatei. Alle 18 verwendeten Artefakte stimmen mit den im Repository hinterlegten SHA-256-Werten überein. Die Tests prüfen die Farbe und den Text für Sonntag, regionalen Feiertag und das Zusammentreffen beider Merkmale sowie die Zuordnung nach lokaler Zeitzone. [Ergebnis mit Prüfsummen](notes-jvm/result.json) · [Wiederholskript](notes-jvm/run.py)

```sh
python3 notes-jvm/run.py /pfad/zum/gepatchten/checkout --report ergebnis.json
```

Im regulären Android-Gradle-Build bestanden alle 16 ausgewählten Tests. Darunter waren neun Robolectric-Tests für die Compose-Oberfläche, fünf Drucktests und zwei Tests der Datumsanzeige. Kein Test wurde übersprungen. Die im Projekt festgelegten Versionen und Prüfsummen blieben aktiv. [Vollständiger Prüflauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47165592130/job/144464664292)
