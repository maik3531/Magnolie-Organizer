# #785 – Lebenszyklus der lokalen Mac-Quellenliste (Teilpatch)

Basis main `8b319a8fa90a59f3124554b5275a3b340b1cdc62`, main.swift Blob `d3f4895bd3a4696079de1c11a8d70d9b43009918`. Der Kontaktassistent ist bereits in cb898d00 übernommen; keine Wiederholung.

Die vorhandene native Menüfunktion listSystemSources unterdrückt Erfolg nach Lock/Restore/Buchwechsel, aber nicht verspätete Fehler. Beim Schließen fehlen Start- und Erfolgsgrenzen. Der Patch ergänzt closePending an beiden Stellen und dieselbe Buch-/Generationsgrenze für Fehler. Ein bereits gestarteter autorisierter Lesezugriff wird nicht abgebrochen; keine neue Berechtigung oder Quellenidentität, keine Datenmutation. Die reguläre Fehleranzeige, Sortierung, leere Liste und Trennung Kontakte/Kalender/Erinnerungen bleiben.

## Tatsächlich ausgeführt

Swift 6.2.1 x86_64 Linux, Swift-5-Sprachmodus, kompilierte extrahierte Original-/Kandidatenmethode mit deterministischen Task-/MainQueue-, Quellen- und Host-Doubles. 11/21 Original, 21/21 Kandidat. Ursprünglich acht verspätete Fehler, Erfolg beim Schließen und Start beim Schließen negativ. Erste Harness-Kompilation scheiterte an fehlender impliziter self-Capture des Task-Doubles, korrigiert durch @_implicitSelfCapture; beide endgültigen Varianten kompilierten und liefen. Kein AppKit-, TCC-, echter Apple-Provider- oder nativer Task-Scheduler-Test. Reproduktion auf der angegebenen Basis: `python probe.py /path/to/main.swift` (vor Patchanwendung). Exakter Quelltext-Abgleich der getesteten Funktion sowie beide Diff-Hunks auf der vollständigen entfernten Quelldatei und Rücklauf geprüft.

SHA-256 Originalfunktion einschließlich Schluss-LF: 9d3e5398996c8ccc502292e167722f9762309d2f59272a6d82efec21b39e8385; Kandidat: 30fd4db75081a844855fa6863e3a642b5b4c235a7915bb8c19c87b48f3ca9612; Patch: 3030a775e9323c14b3118b489be1216dd35aefd18811a39bdbd7e643cc2d19e1; ausgeführter Prüfer: 8337dd052bab53615c79014ad9a0ebfbc7b2fb75022505fe52d392e778220234; Ergebnisse: 8713a14979111ce795c3bf0f128ee79525c7313d3db1f33fa90a413fdd25c790.

## Grenzen

Nur Lebenszyklus der bestehenden lokalen Quellenliste. Kein neuer Thunderbird-Provider, keine umfassende Discovery-Integration, kein Gesamtarchiv. Native Abnahme und vollständiger Implementierungsrest #785 bleiben offen. Keine Änderung an Produkt-main.
