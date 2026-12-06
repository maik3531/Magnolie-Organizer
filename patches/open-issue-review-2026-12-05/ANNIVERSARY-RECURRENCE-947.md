# #947 – ICS-Zielbereich bei Zusatz- und Ausnahmedaten (06.12.2026)

Basis [main b82cff8eb34cfdd4903ee2d8af20e3cbe69e1c96](https://github.com/maik3531/Magnolie-Organizer/commit/b82cff8eb34cfdd4903ee2d8af20e3cbe69e1c96), Release [v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b](https://github.com/maik3531/Magnolie-Organizer/releases/tag/v2.0.34). Nicht der historische Lotus-LCS-Informationsverlust aus #569; [dortiger Neuabgleich](https://github.com/maik3531/Magnolie-Organizer/issues/569#issuecomment-7465037519). Nach Dublettenrecherche (RRULE/RDATE/EXDATE/Jahrestag, #845/#212/#222/#464/#379), keine offenen PRs und kein aktiver Bearbeitungsvermerk im neuen Fachissue. #947 zugeordnet und vor Produktpatch rückgelesen.

## Befund und Korrektur

Linux _ics_komponente, Mac ICalendarImport und Tablet ICalendarImport: Ein expliziter Magnolie-Typ kann ohne RRULE selbst bei RDATE/EXDATE/EXRULE/RECURRENCE-ID in die jährlich wiederkehrende Jahrestagsliste geraten. Auch ein alleinstehender Master ohne Regel, der zu einer komplexen Serie gehört, darf nicht umgedeutet werden. Patch begrenzt die bestehende Anniversariumsentscheidung auf die bisherige reine Marker-Legacyform (keine Wiederholungsfelder, kein komplexer Serienverband) oder auf genau eine geeignete jährliche Regel ohne Zusatz-/Ausnahmedaten. Keine Änderung der Provider-BDAY-Regel, der expliziten Jahresregel, des Kategorie-only-Verhaltens oder des eigentlichen Termin-/Rohdatenpfads. Windows ExchangeCodec.cs blob 94cd39abe53ca3afa663af3c1dd36d2af9ec946b auf Tag/main: bereits Ausschluss von RDATE, EXDATE, EXRULE, RECURRENCE-ID; deshalb kein Windows-Patch in diesem Umfang. Mehrere RRULE bei Windows nicht als geprüft ausgeben. Die bestehende Terminprojektion kann komplexe Fälle gesondert darstellen; dieser Patch ist nur die Zielbereichskorrektur, kein allgemeiner Recurrence-Engine-Fix.

## Tatsächlich ausgeführt

Kontrollierte lokale Prädikatsproben: Python 9/15 -> 15/15, Swift (swiftc + ausführbare Probe) 4/10 -> 10/10, Kotlin (kotlinc/JVM) 4/10 -> 10/10; zusammen 17/35 -> 35/35. Künstliche Parserzustände; keine vollständige Parserausführung. Python-Entscheidungsblock wörtlich auf Tag und main verglichen. Swift/Kotlin verwenden die originalen und korrigierten Jahresprädikate, simulierte Property-/Parserinputs. Fälle: Marker-only Legacy, einfache Jahresregel, befristete Jahresregel, RDATE, EXDATE, EXRULE, detached, Master mit detached Kind, RRULE+RDATE, alternative erlaubte Jahressyntax (Portproben); Python zusätzlich unmarkierte Lotus-Form mit/ohne RRULE, doppelte RRULE, mehrtägiger Termin, erzwungene Kalenderzuordnung und getrennte Nextcloud-BDAY-Gegenstelle (Double). Keine private Datei. Native Compiler für die Prädikate, keine nativen Mac/Android-Gerätetests.

Drei Produkthunks je auf Tag/main, drei Testhunks auf main mit vollständig gelesenem Dateiinhalt kontextgenau vorwärts/rückwärts textuell geprüft (9 Datei-/Pin-Kombinationen). Die neuen vollständigen Import-Regressionsfälle sind im Patch in bestehenden Testdateien ergänzt, aber hier nicht ausgeführt; git-DNS, fehlender Checkout und fehlendes .NET. Der Mac-Testhunk benutzt einen erst in main vorhandenen Testanker, das Gesamtpaket ist auf main ausgerichtet. Kein Git-Apply-CLI, keine vollständige Python/Swift/Kotlin-Produkttest-Suite und keine UI-/SaveACK-/Roundtrip-/Paketabnahme. Nächster konkreter Schritt: diese neuen Importtests auf tatsächlichen Kandidaten ausführen, anschließend Roundtrip-/Serienanzeige samt detached Paar, Provider-BDAY und Windows-Kontrollpfad. Vor Übernahme aktuellen main und Reservierungen erneut prüfen. Kein Produkt-main-Merge, kein Release.

[Einzelpatch](947-anniversary-recurrence.patch) · [Quellbindung](947-anniversary-binding.json).

## Lokale Prädikat-Ergebnisse

| Fall | Python alt → neu | Swift/Kotlin alt → neu |
|---|---|---|
| Marker-only | true → true | true → true |
| Annual | true → true | true → true |
| Finite annual | false → false | false → false |
| RDATE | true → false | true → false |
| EXDATE | true → false | true → false |
| EXRULE | true → false | true → false |
| Detached | true → false | true → false |
| Parent with detached child | true → false | true → false |
| Annual + RDATE | true → false | true → false |
| Annual alternate syntax | nicht separat geprüft | true → true |
| Unmarked Lotus, with/without rule | false → false | Quellkontrolle |
| Duplicate RRULE | false → false | nicht separat geprüft |
| Multi-day / forced calendar | false → false | nicht separat geprüft |
| Provider birthday (Double) | true → true | nicht separat geprüft |

Wahr bedeutet Entscheidung für den Jahrestagsbereich bzw. das Jahresprädikat der Portproben, nicht erfolgreicher Komplettimport. Die Kombination RRULE+RDATE wurde als kontrollierter Zustand geprüft; seine konkrete vollständige Projektion ist mit den beigefügten Dateitests zu bestätigen.
