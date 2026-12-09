# #272 – unabhängige Dateinutzerabfrage, Diagnosekandidat (09.12.2026)

Basis Produkt-main 63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e; Reviewparent 8fca09c7ff048f5d79f87adb83f971ab9272f0d2. Nur Testquelle geändert, kein Produktcode. Bestehende native Diagnose und Workflow bleiben. Nicht separat auf Produkt-main anwenden.

Die bisherige Vier-Phasen-Probe beobachtet Pipe-Kernel-PID, Browserimage, Elternkette und Profilargument. Die neue Abfrage registriert ausschließlich die konkrete parent.lock-Datei beim Windows Restart Manager und liest die derzeit gemeldeten Ressourcenbenutzer mit PID und exaktem FILETIME-Startwert. Kein RmShutdown, RmRestart, Fremdprofil oder Kontozugriff. Begrenzter Puffer (256 Einträge, maximal vier Wiederholungen bei ERROR_MORE_DATA), Fehler werden separat von leerer Liste ausgegeben. Kontrollfall: frischer separater Fixture-Ordner, ein eigener PowerShell-Kindprozess hält die Datei exklusiv und gibt sie anschließend frei. Vergleich gegen den Halter und den Testprozess; vor/nach der Sperre ebenfalls abfragen. Nachweis der realen Runtime in cold/reconnect/warm/warm-reconnect und nach Stop. Nur Status, Anzahl und Identitätsübereinstimmung protokollieren.

Auswertung: Eine erfolgreich abgefragte Liste mit passender PID/Startzeit ist ein zusätzlicher unabhängiger Ressourcenbenutzernachweis; nicht die Identifikation eines konkreten Sperrhandles, kein Authentifizierungsvertrag. Fehler, fehlende Datei, leere Liste und abweichender Benutzer bleiben unterscheidbar und sind kein Freigabesignal. Die Kontrolle muss zuerst plausible Ergebnisse liefern, bevor reale Beobachtungen bewertet werden. Handoff wird weiter nur beobachtet. Kein Provider-, Aktivierungs-, Digest- oder installierter Paketnachweis.

Dokumentation: https://learn.microsoft.com/en-us/windows/win32/api/restartmanager/nf-restartmanager-rmgetlist und https://learn.microsoft.com/en-us/windows/win32/api/restartmanager/ns-restartmanager-rm_unique_process.

Vor Veröffentlichung nur Quellanker geprüft, keine Kompilierung/native Ausführung in diesem Lauf; nach Push CI auf exaktem Commit auswerten. Kein main-Merge, kein Release.
