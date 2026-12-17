# #194 – Desktop-Snapshot-ACK: Typ und Korrelation (17.12.2026)

Basis main 5c67577ebdf10fb07383c877ca5f7662693e5b42, v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026). GitHub-REST-Releases (17) erneut gelesen; kein neuerer stabiler Release, Notes-Tag 1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. Öffentliche Suche ohne Projekttreffer. #113, #194, #128/#691, AGENTS.md und ARBEITSSTAND.md gelesen; #128/#691 offen. Älteste 25 offene Suchresultate gelesen, keine vollständige neue Inventarbewertung. Eigene Teilreservierung 7805081463.

Synthetische ACK-Typgrenze: Die echte App.mutationsSnapshot-Methode beider Desktop-Webroots akzeptiert jeden truthy Wert als Erfolg; etwa "false", 1, {} oder [] lösen dadurch die geschützte Aktion aus. Token werden in Strings umgewandelt; ein Array ["t"] trifft den wartenden Stringtoken. Null/undefined verursachen vorher eine Ausnahme, negative unbekannte und doppelte ACKs unnötige Fehlermeldungen. Windows BridgeDispatcher.cs liefert explizit boolesche ok-Werte. Kein realer falscher nativer ACK oder Datenverlust nachgewiesen.

Kandidat: nur exakt korrelierte Stringtoken und ok === true gelten als Erfolg; negative/ungültige ACKs zum passenden Token schließen einmalig mit vorhandener Fehlermeldung ab; fremde oder doppelte Tokens ignorieren. Keine Lockerung der Snapshot-Pflicht, keine Änderung an nativen Aufrufen oder Zeitlimits. Kein neuer Produktpfad, kein Tablet-Fix.

Node 22.16.0: 18 tatsächliche isolierte Hostfälle an dem originalen und korrigierten Callback, 6/18 vorher -> 18/18 nachher. Die Originalmethode ist in allen vier Quellpins exakt einmal textgleich, vier vollständige Vor-/Rückrekonstruktionen im Text, daher keine vierfachen ausgeführten Testläufe behauptet. Blob-/Zeilennachweis: 
- 5c67577ebdf10fb07383c877ca5f7662693e5b42 magnolie-organizer/web/anwendung.js @ f0199573223d34a7c877dddac44a899d6d7004f1 (Zeile 39202)
- a70e3f2ee2cdaf3480757d9c871b3ac7f060820b magnolie-organizer/web/anwendung.js @ f61b99afa2011f57b0d504378ef008bb3cbe2bd3 (Zeile 38533)
- 5c67577ebdf10fb07383c877ca5f7662693e5b42 magnolie-organizer-windows/app/web/anwendung.js @ 324c8b9b3b617d1e067b41da2573f78a02c97075 (Zeile 37867)
- a70e3f2ee2cdaf3480757d9c871b3ac7f060820b magnolie-organizer-windows/app/web/anwendung.js @ 234660842c215f55f3374da28e3821bf12de8b7f (Zeile 37097)

Probe: node 194-duplicate-snapshot-ack-types-20261217-probe.cjs. Der gespeicherte Probequelltext enthält die im lokalen Lauf verwendeten identischen Callbacktexte und Testbedingungen. Kein vollständiger GUI-, nativer Snapshot-/SaveACK-, C#- oder CI-Lauf. JSDOM fehlt, Git-DNS blockiert; kein tatsächlicher Dauerlauf. Der Teilpatch betrifft die gemeinsame Callbackgrenze und ist unabhängig vom vorherigen Editor-/Dialogguard; vor Übernahme gemeinsam testen. Fehlende ACKs/Timeout-Langzeitbereinigung und MCP-Auftragsvertrag bleiben offen. Keine neuen Issues/PRs, kein eigener main-Merge, kein Release.
