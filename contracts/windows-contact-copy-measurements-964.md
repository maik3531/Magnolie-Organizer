# Windows: Messung des Kontaktgeburtstags-Tests (#964)

## Anlass und Umfang

[Issue #964](https://github.com/maik3531/Magnolie-Organizer/issues/964) belegt
einen sporadischen Abbruch von `contact-copy-birthday.js` im synthetischen
Transport-Wartebudget. Ein späterer Windows-Archivlauf bestand auch mit dem
unveränderten Originaltest. Ein einzelner grüner Lauf des bisherigen
[Wartebudget-Kandidaten](https://github.com/maik3531/Magnolie-Organizer/commit/75497c3e876be843a643d64279ba2a744b33b55c)
beweist deshalb keine Ursache des ursprünglichen Ausfalls.

Basis dieses Messpatches ist `main`
`63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e`. Die beiden Produkt-Webquellen,
Kontakt-/DAV-Logik und Speicherbestätigungsregeln bleiben bytegleich. Alle
321 bisherigen fachlichen Assertions bleiben erhalten. Die Erweiterung
betrifft den Test-Harness, seine gezielten Vertragsprüfungen und deren
Aufnahme in den vorhandenen Testlauf. Der allgemeine Windows-Workflow und
das Paketverfahren werden nicht geändert.

## Zwei ausdrücklich verschiedene Wartemodi

Standard ist `deadline`: ein monotones Budget von 5 Sekunden pro Operation
wie im bisherigen Kandidaten, mit einem kurzen echten Timer-Yield zwischen
den synthetischen Pumpen. Eine einzelne, dauerhaft offene Pumpe wird ebenfalls
begrenzt. Ein bereits erfülltes Operationsergebnis verdeckt keine hängende Pumpe.
Der Deadline-Timer prüft die verbleibende Zeit erneut, damit Millisekundenrundung
das Budget nicht vorzeitig beendet.

`MAGNOLIE_CONTACT_WAIT_MODE=legacy` aktiviert zu Messzwecken die ursprüngliche
Grenze von 100 Pumpen zu je acht `setImmediate`-Durchläufen, ohne neue
Timer-Yields und ohne anschließenden Wiederholungsversuch. Der Vergleich kann
weiterhin fehlschlagen. Ein Erfolg nach mehr als 100 Pumpen im Deadline-Modus
ist kein Originalreproduktionsbeleg, weil dessen Timer-Yields das Scheduling
verändern. Auch die Beobachtung selbst verursacht einen kleinen Messaufwand.

Das Budget ändert keine Produkttimeouts. Die Fenster-Timer des vorhandenen
JSDOM-Harness sind synthetisch und laufen nicht wie native Produkttimer ab.
Eine blockierte JavaScript-Ereignisschleife kann kein JavaScript-Timer
unterbrechen; die vorhandene äußere Prozessgrenze bleibt dafür maßgeblich.

## Messausgabe und Auswertung

`CONTACT_COPY_MANIFEST` enthält Betriebssystem, Architektur, Node-/Bun-Version,
Prozessnummer, optional den CI-Commit und SHA-256 der beiden tatsächlichen
Webquellen sowie des Tests und seiner Harness-Dateien. Die Hashes werden
außerhalb der Operationsmessung berechnet. Die Quellpfade zeigen auch, ob
die eingebettete Linux-Quelle eines Windows-Quellarchivs verwendet wird.

`CONTACT_COPY_DIAGNOSTIC` beginnt jeden gemessenen Vorgang mit einem
`type: "start"`-Datensatz und endet mit `type: "result"`. Startmarken helfen,
den zuletzt begonnenen Vorgang zu erkennen, falls ein Prozess vor dem
Ergebnis endet. Gemessen werden die tatsächlichen MCP-Aufrufe und die
Bestätigung des Dateiimports, keine vollständige native GUI-Sitzung.

| Feld | Bedeutung |
| --- | --- |
| `source`, `context`, `operation`, `label` | Webwurzel, Testfenster und konkrete Operation |
| `mode`, `elapsedMs`, `pumps`, `pumpsStarted` | Warteverfahren, monotone Dauer und abgeschlossene/gestartete Pumpen |
| `pumpInFlight`, `currentPumpElapsedMs`, `maxPumpMs`, `maxYieldGapMs` | Noch offene Pumpe und beobachtete Scheduling-Dauern |
| `digest` | Gestartete, abgeschlossene, abgewiesene und offene echte Digest-Aufrufe; Dauer und Alter der ältesten offenen Anfrage |
| `transport.save`, `transport.snapshot` | Gesendete Anfragen, synthetisch zugestellte ACKs, offene Anfragen und nicht passende ACKs |
| `pendingAtStart` | Bereits vor Operationsbeginn offene Transportanfragen |
| `mcp` | Passende/fremde Antworten sowie fachlicher Toolfehler oder JSON-RPC-Fehler |
| `process` | Prozessnummer, CPU-Zeitdelta und residenter Speicher am Messende |
| `events`, `droppedEvents` | Bei Fehlern maximal 64 letzte Ereignisse und Zahl verworfener älterer Ereignisse |

`acked` bedeutet ausschließlich Zustellung an den synthetischen Handler;
`ackSemantics: "synthetic-handler-dispatch"` macht das ausdrücklich. Erst die
unveränderten fachlichen Assertions prüfen den gespeicherten Zustand. Eine
Operation ohne Snapshot-Anfrage benötigt nicht zwangsläufig einen Snapshot.
Eine erfüllte MCP-Transportpromise kann eine erwartete fachliche Fehlerantwort
enthalten, etwa bei einem ungültigen Geburtstag; dies wird getrennt erfasst.

Die Ergebnisarten sind `fulfilled`, `rejected`, `pump-error`, `timeout` und
`legacy-limit`. Fehlerobjekte und auch Ablehnungen wie `null`, `undefined`,
`0` oder `false` werden unverändert weitergereicht. Es gibt keinen Retry,
keine Ersetzung durch Erfolg und keine automatische Verlängerung des Budgets.

Der Digest-Beobachter gibt die originale Promise zurück und ruft die native
Methode mit dem richtigen Empfänger auf. Späte Digest-Abschlüsse bleiben
ihrem ursprünglichen Messvorgang zugeordnet. Transportereignisse werden
dem aktiven Vorgang zugeordnet; der echte Test beendet den Kontext beim
ersten Wartefehler und startet dort keine Folgeoperation.

Die Ausgabe enthält keine Buch-/Kontaktinhalte, Speichertexte, Digestdaten
oder ursprünglichen Anfragekennungen. Korrelationen verwenden lokale
laufende Nummern. `MAGNOLIE_CONTACT_TRACE=1` ergänzt den begrenzten
Ereignispuffer auch bei erfolgreichen Vorgängen. Der vorhandene Testrunner
übernimmt stdout/stderr bereits in das reguläre Archivlog.

## Ausführung

Nach der üblichen Vorbereitung der gesperrten JS-Abhängigkeiten,
Zeitzonendateien und des deutschen Linux-Webkatalogs im Windows-Quellordner:

```powershell
node tests/contact-copy-diagnostics-cases.js
bun tests/contact-copy-birthday.js
$env:MAGNOLIE_CONTACT_WAIT_MODE = 'legacy'
bun tests/contact-copy-birthday.js
Remove-Item Env:MAGNOLIE_CONTACT_WAIT_MODE
```

Ein Legacy-Abbruch ist ein Diagnosebefund mit Nichtnull-Exit, kein bestandener
321-Assertions-Lauf. Die getrennten Reviewwerkzeuge verzögern optional nur die
Auslieferung eines tatsächlich berechneten Digest-Ergebnisses um 25 ms. Sie
gehören nicht zum Zielpatch. Ein grüner Reviewjob bestätigt den Messvertrag,
nicht die Ursache des historischen sporadischen Abbruchs.

## Prüfstand am 10.12.2026

- 20 gezielte Harness-Vertragsfälle unter Linux/Node 24.22.3 bestanden:
  100/101-Pump-Grenze, fehlender Abschluss, offene Pumpe, verspäteter Abschluss,
  identische/falsy Ablehnungen, echte Digest-Ergebnisse und Promise-Identität,
  verspäteter Digest, ACK-Korrelation, MCP-Fehlerantworten und Datenbegrenzung.
- Die lokale integrierte Node-Probe bestand alle 321 Assertions im normalen
  Deadline- und Legacy-Modus sowie mit absichtlich verzögertem Digest im
  Deadline-Modus. Dieser komplette Probenlauf enthielt noch 19 Helperfälle;
  die zusätzliche Gegenprobe für erfüllte Operation plus offene Pumpe wurde
  anschließend separat erfolgreich ergänzt. Der abschließende Windowslauf
  muss den endgültigen Quellenstand prüfen.
- Kontrollierter Legacy-Abbruch bei verzögerter Digest-Auslieferung:
  `organizer_contact_read`, 100 Pumpen, 3,802 ms, ein offener Digest,
  keine Speicher-/Snapshot-Anfrage und keine MCP-Antwort. Das belegt die
  Messung dieser absichtlich herbeigeführten Verzögerung.
- Der gezielte Windows-/Bun-Nachweis steht beim ersten Sichern noch aus.
  Vollständiges Archivgate, native Providerzustellung und Paketabnahme sind
  dadurch nicht belegt; insbesondere bleibt der getrennte #161-Katalogbefund
  außerhalb dieses Patches. Die ursprüngliche sporadische Ursache bleibt offen.
