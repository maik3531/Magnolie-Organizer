# #786 – macOS native Systemkonten: Kandidatensuche ohne wiederholte Vollscans (07.12.2026)

## Basis und Koordination

Main `e002438e3594f0102c76f7ca9370ab6602b55584`; veröffentlichtes Mac-Beta-Paket 1.0.1 in v2.0.34 @ `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. Die vollständige JS-Produktdatei ist auf beiden Pins text- und blobidentisch: `ed432444951b1cc941a538e3d19043763f2f83ef`. Aktiver eigener Teilvermerk [7474916023](https://github.com/maik3531/Magnolie-Organizer/issues/786#issuecomment-7474916023). #786-Thread und offene PRs gelesen, keine parallele Implementierungsreservierung für diesen Umfang sichtbar. Geschlossene #770/#775/#777 betreffen Kopierimporte, nicht diesen Abgleich.

Die historischen Patches d57ef304, c903f436, a0714589 wurden geladen. In neun Kern-/Host-/UI-/Testdateien der beiden Produktpatches wurden pro Pin 23 von 24 Hunk-Nachbildern exakt wiedergefunden, eines weicht ab: in SystemAccountSync.swift wurde die alte 408-Zeilen-Neudatei später an der gleichzeitigen Änderungsbedingung auf einen verschachtelten, fachlich gleichartigen if umgestellt (407 historische Zeilen in Reihenfolge, eine ersetzt). Acht der neun vollständigen Dateien sind release/main blobidentisch; nur main.swift unterscheidet sich, seine zwölf historischen Nachbilder sind auf beiden Pins vorhanden. Keine vollständige Serienanwendbarkeitsprüfung der Dokumentations-/Randdateien und kein blindes erneutes Anwenden der Originalserie. Native manuelle Feldsynchronisation ist angebunden (SystemAccounts.swift meldet true, SystemAccountSyncHost/Projection/Ledger vorhanden); automatischer Scheduler bewusst nicht aktiv (macOSBetaStartSelectedSystemSync(stumm) kehrt bei stumm zurück). Feature-Matrix bestätigt weiterhin fehlendes Create/Delete, Serien, automatische Läufe, Notes-Rückschreiben und native Abnahmen.

## Reproduzierter Performancebefund

`macOSBetaPrepareSystemSync` ruft für jede geänderte Zeile `probed[key].filter` auf der ganzen normalisierten Sammlung auf. Bei 10.000 Terminzeilen und 100 geänderten Zeilen wurden 1.000.000 Besuche der normalisierten Zeilen gezählt. Der Kandidat sammelt geänderte Zeilen und IDs, durchläuft nur betroffene normalisierte Sammlungen einmal und indexiert nur benötigte IDs. Doppelte Treffer werden weiterhin als ungültig behandelt; unveränderte Zeilen bleiben exakt, Aufgabenreihenfolge und sonstige Buchfelder erhalten. Keine Änderung der Freigaben, Identitäten, Normalisierung, Native-Write-/Journal-/SaveACK-Grenzen. Zusatzspeicher für die geänderten Zeilen und IDs, nicht für alle normalisierten Zeilen. Der einzelne Änderungsfall hat dieselbe Zahl von Suchbesuchen; zusätzliche Mengen-/Map-Operationen sind nicht als gemessene Zeitersparnis zu werten.

## Tatsächlich ausgeführte V8-Hostprobe

Originalmethoden macOSBetaSyncCanonical und macOSBetaPrepareSystemSync aus beiden identischen Pins (ein Lauf pro Variante, nicht doppelt gezählt), mit kontrollierten Doubles für normalisiere, preserve und Current-Guard; UTF-8-Längenzähler via encodeURIComponent für die Testfixture. Kandidatenbildung und Rücktransformation des exakten Textblocks stellen den Originaltext wieder her. Kein vollständiger Git-Checkout (DNS-Auflösung scheitert), kein git apply in diesem Lauf, keine reale Zeit-/RAM-Messung, kein WKWebView/EventKit/Contacts/Keychain-/Paketlauf. Die nachstehende Node-Verpackung reproduziert denselben Probenkörper mit realem TextEncoder; sie wurde nicht zusätzlich als Node-Datei ausgeführt.

- PASS – unchanged: {"termine":0,"kontakte":0,"aufgaben":0} -> {"termine":0,"kontakte":0,"aufgaben":0}; erwartet true, erhalten true
- PASS – one change: {"termine":20,"kontakte":0,"aufgaben":0} -> {"termine":20,"kontakte":0,"aufgaben":0}; erwartet true, erhalten true
- PASS – 100 changes / 10000 rows: {"termine":1000000,"kontakte":0,"aufgaben":0} -> {"termine":10000,"kontakte":0,"aufgaben":0}; erwartet true, erhalten true
- PASS – mixed collections and new row: {"termine":84,"kontakte":1,"aufgaben":1} -> {"termine":21,"kontakte":1,"aufgaben":1}; erwartet true, erhalten true
- PASS – duplicate changed identity: {"termine":21,"kontakte":0,"aufgaben":0} -> {"termine":21,"kontakte":0,"aufgaben":0}; erwartet false, erhalten false; Invalid system synchronization candidate.
- PASS – duplicate untouched identity: {"termine":21,"kontakte":0,"aufgaben":0} -> {"termine":21,"kontakte":0,"aufgaben":0}; erwartet true, erhalten true
- PASS – missing changed identity: {"termine":19,"kontakte":0,"aufgaben":0} -> {"termine":19,"kontakte":0,"aufgaben":0}; erwartet false, erhalten false; Invalid system synchronization candidate.
- PASS – wrong epoch: {"termine":0,"kontakte":0,"aufgaben":0} -> {"termine":0,"kontakte":0,"aufgaben":0}; erwartet false, erhalten false; Invalid system synchronization candidate.
- PASS – wrong run: {"termine":0,"kontakte":0,"aufgaben":0} -> {"termine":0,"kontakte":0,"aufgaben":0}; erwartet false, erhalten false; Invalid system synchronization candidate.
- PASS – wrong phase: {"termine":0,"kontakte":0,"aufgaben":0} -> {"termine":0,"kontakte":0,"aufgaben":0}; erwartet false, erhalten false; Invalid system synchronization candidate.
- PASS – stale second guard: {"termine":20,"kontakte":0,"aufgaben":0} -> {"termine":20,"kontakte":0,"aufgaben":0}; erwartet false, erhalten false; stale guard

11/11 Vergleichsszenarien bestanden. 99 % weniger Suchbesuche im 10k/100-Fall; keine Aussage über Gesamtlaufzeit. Patch vorwärts/rückwärts textuell auf beiden gleichen Pins, keine native Freigabe. Der Patch ist ein Teilpatch, nicht die Erledigung von #786. Nächster Schritt im Issue: integrierter Projektions-/Hosttest mit echter Normalisierung, Swift-DTO/Recovery-/Provider-Abnahme und dauerhafter automatischer Scheduler unter den bereits dokumentierten Freigabegrenzen. Kein Merge/Release.
