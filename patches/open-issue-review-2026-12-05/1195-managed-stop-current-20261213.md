# #1195 – unabhängiger Quell- und CI-Abgleich 13.12.2026

Basis: Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`; main `816af29bc28a91f7f35fb4b7685b3e3352d58c07`; Vergleich mit `ae099641c8a45a4493daa141823a7dac2fe6f8cd`: zwei Commits und fünf geänderte Pfade, keine Desktop-Webdateien. Fachissue wurde bereits durch Codex geschlossen. Alle sieben vorherigen Kommentare gelesen; kein eigener Fix/keine neue Reservierung. [Fachnachtrag](https://github.com/maik3531/Magnolie-Organizer/issues/1195#issuecomment-7680180909) rückgelesen.

## Selbst ausgeführte V8-Hostprobe

Vollständige JS-Dateien per gepinntem GitHub-Dateizugriff geladen, über Function in einem kontrollierten V8-Host mit synthetischen Thunderbird-APIs und Native-Port-Doubles ausgeführt. Kein Node-CLI, keine echte Gecko- oder Windows-Ausführung. Für jeden Pin eigene Instanz: managed=true, pid=42, profile=test-profile; gestoppter Provider mit Startzähler; leere Fensterliste mit Enumerationszähler. Aufruf environment mit purpose=shutdown, anschließend normaler environment-Aufruf, danach unmanaged shutdown. Background separat mit synthetischem Port, je Request 100 Microtask-Schritte; Provider-Ping bei false wirft, bei true liefert protocol=1/ready=true. Timer ersetzt, keine Zeitmessung.

| Bedingung | Release | main |
|---|---|---|
| Shutdown Profil/PID/managed erhalten | PASS | PASS |
| Kein Providerstart bei Shutdown-Zweck | FAIL (1) | PASS (0) |
| Keine Fensterenumeration bei Shutdown-Zweck | FAIL (1) | PASS (0) |
| Normaler Providerstart | PASS (1) | PASS (1) |
| Persönliches Profil bleibt unmanaged | PASS | PASS |
| Shutdown-Identitätsantwort | PASS | PASS |
| Kein Provider-Ping bei Shutdown-Zweck | FAIL (1) | PASS (0) |
| Normaler Ping bei fehlender Bereitschaft | PASS | PASS |
| Normaler Ping bei Bereitschaft | PASS | PASS |
| Summe | 6/9 | 9/9 |

Release-C#-Stop ruft environment ohne purpose auf; main setzt purpose=shutdown. C# nur gelesen, nicht selbst kompiliert. Der Hosttest benutzt auf Release absichtlich die neue Zweckangabe als negative Gegenprobe, die dort noch ignoriert wird; kein nativer Hänger oder Nutzeraufrufer reproduziert.

Gitblobbindung (Release → main):
- ManagedInternetAccounts.cs: ff95f4af7c1cb2ad1074fb3fb6689d3a518d5078 → 09bc579203f6d44c2bac1cf092dede88c847ffcf
- app/thunderbird/api.js: 3eebb043adcf7a2a1b939525d645d8d34daa5100 → 1397eea7318d759139c33feddf59e7ca5b60a262
- app/thunderbird/background.js: 486c77a581758d7cc8fca80e2e339601b8df829e → 39f1b8a435b5ffc7cbe3e45ad103d33f28ed8244
- main tests/thunderbird-environment.js: d1dacc040f9744c9d5dcfa863fd834c0776ff279

## Native Fremdbelege (Originaljobs gelesen, nicht wiederholt)

[Job 151226865769](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49160147022/job/151226865769) success, Reviewhead 2656025a222b4d808ff6664bb2a4e6260626d46d; [Job 151223641543](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49159143350/job/151223641543) failure, Reviewhead b2aaf6cb26a3484e669d7f52940df17cfaf24eb8. Originalskripte run.ps1 beider Pins gelesen: identischer Patch-SHA256-Sollwert fe5673a46d0036b5edc58116c643b26ed3c26695520e12409cb204e75db77f84 (nicht selbst neu berechnet), git apply/check vor Build, vier Zielblobprüfungen stimmen exakt mit main überein. Das unveränderte Review-HEAD enthält noch die Releaseblobs; die explizite Patchanwendung und Hashprüfung im Runner sind die maßgebliche Bindung, nicht allein der Head. Der erfolgreiche Job endet mit EARLY STOP PASS und OFFLINE ACCOUNTS PASS. Der frühere Job meldet READY PASS vor späterem Fehler im Frühstart-Beobachter. Kein Gesamtpass des früheren Jobs.

Die nachgewiesene Quellkorrektur ist übernommen. Ursprünglicher Nutzer-Aufrufer nicht rekonstruierbar; synthetische Offline-Konten keine echte Cloudabnahme. Store-/Direct-Paketprüfung bleibt unter #113 offen. Kein zusätzlicher Produktpatch, kein Merge/Release, keine eigene Issue-Schließung oder Wiederöffnung.
