# #1075 – isolierter Diagnosekandidat, kein Produktfix

Basis main `bae3930cf20e34ebae8bf2ca2a5bc7f8b18c963c`; Release v2.0.34 @ `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b` (Tablet-Paket 1.0.1 Beta). Kandidatencommit `9c0efa3892ceda1eaf9c15f549f4228c5d5de5fc`, drei Quell-/Testpfade, kein Merge.

## Beleg und Quellverdacht

Die drei Original-Importbeobachtungen aus #947 (Run 48975549340) zeigen vor dem Picker `Failed`, obwohl `ready=true`, `documentBusy=false`, keine aktive Anfrage und leere Kalenderbasis vorliegen. Die Dateikette ist bestanden, keine Ursache des generischen Textes bewiesen. `MainActivity.kt` (Originalblob 587e8bd2864a39c7ec6f541ce3cd27a14308439a) enthält zwei ununterscheidbare generische Pfade: Listener-Parse/Dispatch (ursprünglich Zeilen 249–257) und Standard-Workerfehler (337–350). `tablet.js` Blob 6912351b81d501af7164441d46c6feac1a153b51 überträgt error/notice in die Statusanzeige. Ein abgelehnter Vor-Ready-Aufruf oder Reminder-Worker ist nur Hypothese. Andere generische Export-/Printfehler sind nicht als Startup-Ursache nachgewiesen.

## Änderung

Nur Debug-Activity (`FLAG_DEBUGGABLE`), höchstens 32 Logeinträge pro Activity, Tag `MagnolieBridge`. Feste Klassifikationen für Parse/Dispatch/Worker und bekannte Kommandos, Fehlerklasse aus fester Liste, Generation/Ready/Fence/Sequenz. Keine Nutzdaten, Rohkommandos, Session-/Revisionswerte, Ausnahmeinhalte oder Stacktraces. Unbekannte Kommandos und Ausnahmen werden zu 'other'. Der ursprüngliche Fehlercallback, die Abbruchregeln, der Speicherschutz und die ICS-Funktionen bleiben erhalten. Keine Änderung der Statusanzeige auf Verdacht. Die zwei Standard-Worker-Aufrufe erhalten feste Namen. Andere operationseigene Fehlerwege bleiben unverändert.

## Prüfungen

[Hostlog](host-test.log): **5/5** gezielte Methoden mit Kotlin/JVM 1.9.0 und JDK 21; identischer Produkt-Helfer, mechanisch aus den fünf JUnit-Methoden erzeugter Hostharness (siehe [Generator](host-harness.py)). JUnit-JAR fehlt, deshalb reguläres JUnit nicht ausgeführt. Git-generierter [Einzelpatch](1075-bridge-diagnostic.patch) aus dem Kandidatencommit: alle 3 Pfade, 7 Hunks vorwärts und rückwärts gegen vollständige GitHub-Dateiinhalte exakt überprüft (siehe [Verifikation](verification.json)); kein lokales git apply, kein Android-Compiler-/native Activity-/Gerätenachweis. Lokaler Git-DNS blockiert. 

Wiederholung im vorhandenen regulären Android-Tablet-Komponentenlauf: Debug-Kandidat mit unveränderten Zeit-/Ressourcengrenzen bauen, kalte Startup-/Dateistufen ausführen, `MagnolieBridge` mit vorhandenen `MagnolieStartup`-Ereignissen und erstem Status-Fehler korrelieren. Wenn kein passender Eintrag vorliegt, andere Callback-Quelle gezielt prüfen. Erst nach tatsächlicher Reproduktion eng korrigieren. Negative Kontrollen: ungültige Session/Revision, gesperrter Restore, echte Fehler bleiben sichtbar; #947-Dateikette erneut nur bei geänderten Eingaben. Keine native Abnahme oder Releasefreigabe behaupten.
