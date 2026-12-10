# #964 – getrennte Windows-Messprobe

Diese Dateien und `.github/workflows/review-964-contact-copy-measurement.yml`
sind ausschließlich Reviewwerkzeuge. Sie gehören nicht zum Zielpatch.
Die Produktquellen bleiben auf dem geprüften `main`-Stand
`63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e`.

Die Probe führt auf Windows 2022 mit Bun 1.4.4 und dem vorhandenen Node jeweils
die Helper-Verträge und vier getrennte Kontaktgeburtstags-Läufe aus:
Deadline, Legacy, Deadline mit 25 ms absichtlicher Auslieferungsverzögerung
des echten Digest-Ergebnisses und Legacy mit derselben Verzögerung.
Es gibt keinen Wiederholungsversuch nach einem Fehler. Alle ursprünglichen
321 Produkt-Assertions müssen in beiden Deadline-Läufen erfolgreich bleiben.

Ein Legacy-Lauf darf entweder vollständig bestehen oder mit dem explizit
gemessenen `legacy-limit` nach genau 100 Pumpen enden. Bei absichtlich
verzögertem Digest muss dort zudem ein offener Digest gemessen worden sein.
Andere Nichtnull-Exits, Signale, Timeouts oder fehlende Prüfzusammenfassungen
lassen die Probe scheitern. Ein erfolgreicher Legacy-Lauf wird ausdrücklich als
`boundary-not-reproduced` festgehalten: 25 ms künstliche Verzögerung garantieren
auf einem langsamen Host keine Überschreitung der Schleifengrenze.
Die deterministische 101-Pump-Probe ist separat in den Helpertests enthalten.

`report.json` hält Quellhashes, den GitHub-Commit, Laufzeitversionen, Rückgabecodes,
Zeitdauern, Assertionzahlen und die jeweilige Bewertung fest. Vollständiges stdout
und stderr bleiben pro Lauf in getrennten Dateien erhalten. Eine erwartete
Legacy-Grenzüberschreitung ist ein Diagnosebefund und wird nicht als bestandener
321-Assertions-Lauf ausgegeben. Ein grüner Reviewjob bestätigt den Messvertrag,
nicht die Ursache des ursprünglichen sporadischen Windows-Abbruchs.

Lokal nach der normalen Vorbereitung der Zeitzonen, des deutschen Katalogs und
der gesperrten Testabhängigkeiten:

```sh
node patches/review-964-contact-copy-measurement-20261210/run.cjs node bun
```

Mit dem Argument `node` allein ist eine Node-Probe möglich; daraus folgt kein
Bun- oder Windows-Nachweis. `MAGNOLIE_964_EVIDENCE` wählt das Ergebnisverzeichnis.
Die Ausführung baut oder installiert kein Produktpaket und prüft keinen nativen
Kontaktprovider. Ergebnisse werden erst nach einem tatsächlichen Lauf ergänzt.
