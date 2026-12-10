# #272 – getrennte Windows-Prozesse / Fälligkeit

Basis: bb5dc58e5eea4e711b0b2fbccae32fd42c501651; main 63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e. Unveränderte OPTIONAL-STAGING und PERSISTENT-SCHEDULE zuerst anwenden; PROCESS-SCHEDULE.patch ausschließlich Testcode, Blob 114a7d51b5e0879e88d67db59aae30700651f52a. Kein neuer Produktcode.

Die CoreTests-Executable startet zehn voneinander getrennte dotnet-Prozesse. Gemeinsame temporäre Fälligkeitsdatei; Erfolg, früher Neustart, Offline-Retry, vorfälliger Neustart, Timer ohne erneuten Aufruf, erneuter Neustart, neuer Generationsschlüssel, gleichzeitiger Lease-Inhaber/Konkurrent und abschließender Neustart. Die echte Windows-Dateisperre wird zwischen zwei gleichzeitig laufenden Prozessen geprüft. Der Timer arbeitet mit tatsächlichen Timer-Callbacks, aber gezielt fortgeschalteter logischer UTC- und Monotonie-Uhr. Exakt fünf Check-Callbacks und keine zusätzliche Ausführung; jeder PID/Exit und Ergebnis wird protokolliert. Keine Netz-/MAR-/Profilaktivierung, keine tatsächlichen 24h/10min, keine installierte GUI. Zeitgrenzen schützen CI. Kein main-Merge/Release.

Vor Veröffentlichung: textueller Program.cs-Hunk auf OPTIONAL-STAGING-Präfix vorwärts/rückwärts geprüft; vollständige Git-Anwendung, native C#-Kompilierung, Tests und Rücknahme durch Windows-CI noch offen.
