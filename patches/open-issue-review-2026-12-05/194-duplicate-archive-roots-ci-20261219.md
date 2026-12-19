# #194 – Archiv-Dublettenprüfung beider Webroots: Original-CI ausgewertet (19.12.2026)

Prüfbasis: main `075f4d883fa1d2cb565fdb4849927329a3e607bc`, kombinierter Kandidat `a66feabdbc9bc1f2ff646ea07fa0285b266ca631`, Testfolgecommit `ddaccafd790e62493c41b6ae97d7efed97e0bf73` (Elternkette erneut gelesen). [Kandidat](https://github.com/maik3531/Magnolie-Organizer/commit/ddaccafd790e62493c41b6ae97d7efed97e0bf73), Testdatei-Blob `038ede606d7ed40c2b192899b57f7595e42590db` frisch gelesen. Der Runner prüft 14 Modi je Root und gibt den Rootmarker erst nach allen 14 erfolgreichen Modi aus.

[Windows x64 CI 50107090772](https://github.com/maik3531/Magnolie-Organizer/actions/runs/50107090772) completed/success, beide Jobs erfolgreich. [Build-Originalprotokoll](https://github.com/maik3531/Magnolie-Organizer/actions/runs/50107090772/job/154493875443) am 19.12. erstmals für den Folgecommit vollständig abrufbar: im Standalone-Archiv **und** im Transport-ZIP-Staging jeweils beide Rootmarker und Exitcode 0; damit 28/28 DOM-Modi pro Durchlauf (56 Modusausführungen, keine 56 unterschiedlichen Fälle). CoreTests 606/606 je Durchlauf. Archivprüfung und unsignierte Transport-ZIP-Inhaltsprüfung grün. Originalauszug (Zeit UTC):

```text
2026-12-17T16:55:52.4073631Z ddaccafd790e62493c41b6ae97d7efed97e0bf73
2026-12-17T17:39:54.3550448Z CoreTests: 606/606 Gruppen bestanden.
2026-12-17T17:46:17.7752606Z TEST START contact-duplicate-review.js
2026-12-17T17:46:20.2657283Z CONTACT DUPLICATE REVIEW PASSED: menu, source bindings, aliases, reference repair and guards C:\Users\runneradmin\AppData\Local\Temp\magnolie-source-2890afaec5a04cf09b5eb8a1d8210070\standalone\Magnolie-Organizer-Windows-2.0.30\app\web
2026-12-17T17:46:22.2675413Z CONTACT DUPLICATE REVIEW PASSED: menu, source bindings, aliases, reference repair and guards C:\Users\runneradmin\AppData\Local\Temp\magnolie-source-2890afaec5a04cf09b5eb8a1d8210070\standalone\Magnolie-Organizer-Windows-2.0.30\shared\magnolie-organizer\web
2026-12-17T17:46:22.2930252Z TEST END contact-duplicate-review.js: status=0, signal=none, error=none, elapsedMs=4517
2026-12-17T18:31:26.4975366Z CoreTests: 606/606 Gruppen bestanden.
2026-12-17T18:38:04.2690924Z TEST START contact-duplicate-review.js
2026-12-17T18:38:06.7225507Z CONTACT DUPLICATE REVIEW PASSED: menu, source bindings, aliases, reference repair and guards D:\a\Magnolie-Organizer\Magnolie-Organizer\magnolie-organizer-windows\.release-staging-b84247eca5ad4d7a8518cc308dcb10ad\source\Magnolie-Organizer-Windows-2.0.30\app\web
2026-12-17T18:38:08.5936235Z CONTACT DUPLICATE REVIEW PASSED: menu, source bindings, aliases, reference repair and guards D:\a\Magnolie-Organizer\Magnolie-Organizer\magnolie-organizer-windows\.release-staging-b84247eca5ad4d7a8518cc308dcb10ad\source\Magnolie-Organizer-Windows-2.0.30\shared\magnolie-organizer\web
2026-12-17T18:38:08.6361039Z TEST END contact-duplicate-review.js: status=0, signal=none, error=none, elapsedMs=4366
```

[GUI-Preflight](https://github.com/maik3531/Magnolie-Organizer/actions/runs/50107090772/job/154493875979) separat: native Probe standalone=BLOCKED, sentinel=BLOCKED; 1028×749 Client, 1024×728 Arbeitsfläche, benötigt 1200×700 Client. Kein gestarteter Produkt-GUI-Kindprozess, guiAcceptance=not-assessed. Offizieller/signierter Paketbau übersprungen; die Archivverzeichnisbezeichnung 2.0.30 ist kein Nachweis eines installierten Release-Tests. Kein neuer CI-Lauf angestoßen, keine neue Produktlogik, kein main-Merge, kein Release. Nur die eigene Teilreservierung 7809954816 für diesen CI-Nachweis beenden. Der vollständige MCP-Auftragsvertrag (Owner/Abbruch/Einzelprüfung/Snapshot/SaveACK) bleibt offen; Windows-Wetter-CoreTests separat.

Aktuelle Release-Basis aus 17 REST-Releases: Linux/Windows/KDE/Handbuch v2.0.34 (05.12.2026) @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b; Notes 1.0.22, Release v2.0.31, Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c; Mac/Tablet 1.0.1 in v2.0.34 als bisherige Beta-Ausgaben, keine neue stabile Abnahme belegt. Main unverändert. Älteste 25 offene Fachissues und 15 offene PR-Suchergebnisse nach Erstellung gelesen, #128/#691 offen; vollständige Inventarneubewertung nicht abgeschlossen. Keine Abschluss-/Pausenbedingung erreicht.
