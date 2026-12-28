# #302 – Writer-Handoff: erweiterter unabhängiger Quellenabgleich, 28.12.2026 03:52

Basis main `94c5bd45e4a6bc81a5c84ea7c70d1a96852b7f58`, sechs neue Commits seit 350be5c54. 17 veröffentlichte Releases, jüngstes v2.0.34 vom 05.12.2026; Einzelrefs v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a, notes-v1.0.22 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. Organizer/Handbuch 2.0.34, Notes 1.0.22 (APK aus v2.0.31), Mac/Tablet 1.0.1 Beta. 100+22 offene API-Objekte, davon 121 Fachissues und 1 PR #1351, nach ursprünglicher Erstellung. Vollständige Einzelneubewertung und Gesamtabschluss nicht erreicht. AGENTS, ARBEITSSTAND, letzte Fortsetzung und #113 (793 Kommentare, jüngste vom 21.12.) gelesen. Neue unabhängige bestätigte Befunde gemäß 20.12. nach Dubletten-/PR-/Codex-Prüfung zulässig; älteste freie nach Erstellungsdatum, schwere Blocker begründet vorziehen; kein Produkt-main-Merge/Release.

## #302: Aufrufer und bestehende Tests getrennt

#300 ist ausdrücklich nur Teilabschluss; dessen Rest wurde in #302 übernommen. #1309/#1313 beschleunigten die Testfixture, kein produktiver Handoff-Nachweis. #302 letzter Kommentar 7689223545 unverändert, bisherige 140 Hostprüfungen vom 14.12. nicht wiederholt. Repository-Code-Suche auf Standardzweig meldet:
- PreparePersonalActorHistoricalSaveAsync: 2 Trefferdateien, BridgeDispatcher.cs und PersonalActorTargetObserverRuntimeTests.cs.
- ConfirmPersonalActorHistoricalRestoreSaveAsync: 2 Trefferdateien, TelefonCoordinator.Actor.cs und derselbe Test.
- _telefon_actor_historisch_speichern: 1 Trefferdatei (Linux-Test); die indexierte Suche erfasst den extensionlosen echten Launcher nicht, deshalb gesondert vollständig gelesen.
- Die Code-Suche ist kein vollständiger dynamischer Aufrufgraph, trotz incomplete_results=false.

Auf dem fest gepinnten main sind Linux-Launcher und Windows-Dispatcher gelesen; außerdem BridgeDispatcher.Sync.cs, BridgeDispatcher.NotesOriginal.cs, BridgeDispatcher.NoteSend.cs, TelefonCoordinator.Actor.cs, beide NativeHistoricalWriterInvocation-Dateien und Linux-/Windows-Testquellen. Die drei zusätzlich geprüften Windows-Dispatcher-Teilklassen enthalten keinen der historischen Prepare-/Writer-/Confirm-Bezüge. Der Windows-Test ruft explizit den Prepare-Einstieg auf (Zeile 429), führt den Writer-/Confirm-Ablauf in der Testumgebung selbst aus (u.a. 211–234). Der Linux-Test ruft ebenso den privaten Einstieg selbst auf (129, 141) und bestätigt später ausdrücklich (185). Das erweitert den bisherigen Abgleich um die tatsächliche Referenzsuche und den Windows-Testaufrufer. Keine Aussage über nicht indexierte oder dynamische Aufrufer außerhalb der geprüften Dateien.

Quellbelege main:
- magnolie-organizer-windows/BridgeDispatcher.cs  cae78cd8bec48186951c4a2fe97ef0d102eff9ef (949, 1164–1180)
- magnolie-organizer-windows/BridgeDispatcher.Sync.cs a03d3f7a7f2d754fbb28f67b50ab8e24f343d0ce
- magnolie-organizer-windows/BridgeDispatcher.NotesOriginal.cs 04c3064922df2851071d06233b7cd07675355f0e
- magnolie-organizer-windows/BridgeDispatcher.NoteSend.cs 5f35ec613b4499c873192dddc14110c5c9ffbc32
- magnolie-organizer-windows/TelefonCoordinator.Actor.cs 493cc1088d737a0115493049f68a63b68e96b80e
- magnolie-organizer-windows/NativeHistoricalWriterInvocation.cs 66447d27a2aab43ddf93197f07d61738cfa9d92d
- magnolie-organizer-windows/tests/PersonalActorTargetObserverRuntimeTests.cs e4b50383a2dff4806f7be73548806aab55d8683a (410–455)
- magnolie-organizer/bin/magnolie-organizer cbb41f3d7603e1cd42829ef77a175baa09101ba5 (29210ff.; 35059 Zeilen, ein Definitionsvorkommen)
- magnolie-organizer/bin/magnolie_personal_actor_writer.py fcf7b0a53a6dd091be85eca2e498513dd82e2c05
- magnolie-organizer/pruefungen/test_personal_actor_historical_file_writer.py a8a2ae1844e954c351c5e193bd060e84218533b1

Von acht vollständig auf Release und main verglichenen Dateipaaren sind sechs blobidentisch (NotesOriginal, NoteSend, TelefonCoordinator.Actor, NativeHistoricalWriterInvocation, Linux-Writer, Linux-Writer-Test). BridgeDispatcher und BridgeDispatcher.Sync haben andere Blobs. Die bisherige offene Handoff-Grenze bleibt: ein produktiver Aufrufer einschließlich tatsächlichem Schreibabschluss wurde nicht nachgewiesen. Vor Implementierung konkrete Zuständigkeit/Produktfluss klären, kein Aktivieren der noch geschlossenen Freigabegrenzen.

Abnahmeanforderungen für diesen Rest: regulärer Aufrufer (nicht direkter Testaufruf), erfolgreicher echter Dateischreib-/Rückleseweg mit passender Speicherbestätigung, kein erneutes Schreiben bei verzögerter Abschlussbestätigung, unveränderte Rechte und Daten bei Ablehnung oder Abbruch, bestehende Wiederherstellungs-/Mixed-/Owner-Grenzen beibehalten, physische Endstände separat prüfen. Keine neuen Laufzeittests, kein neuer bestätigter eigenständiger Fehler, kein Produktpatch. Die dokumentierte Lücke gehört zu #302, nicht neues Issue. Keine Implementierungsreservierung gesetzt.

## Neue Codex-Teilübernahmen: unabhängig anhand aktueller Git-Objekte geprüft

- #292 0957cca801ba1999800a55a8998586683c92aec6: 5/5 betroffene Dateien auf main blobidentisch (Vertrag, Adapter, Ordnerregression, Python-Test, Laufzeitwerkzeug). [Codex-Nachweis](https://github.com/maik3531/Magnolie-Organizer/issues/292#issuecomment-8136094027): 60 + 20 synthetische Fälle; nicht selbst ausgeführt. Tatsächlicher Datenabgleich offen, keine konkurrierende Datenarbeit.
- #272 d2f7638b6e1d82517969f1c69892ecfea90d42c6: Testblob 84b74196edf8fe643659beda32c99c4448864999 identisch. Produktdatei wurde durch den späteren #275-Fix verändert (072fed8bb309d50a804d3cdc34a092f8f110aeee → 102fcc75df300d28c2955f993308a7464362d462). Alle sieben Hunk-Postimages des #272-Fixes sind jedoch vollständig als Text im neuen main vorhanden (47,7,7,14,13,7,11 Zeilen, 7/7). Das ist eine statische Erhaltprüfung, keine native Ausführung. [Codex-Nachweis](https://github.com/maik3531/Magnolie-Organizer/issues/272#issuecomment-8136464393): drei getrennte Prozessfälle, nicht selbst wiederholt; Rollback, Runtimeaktualisierung und echter Anbieterstart offen.
- #275 79a96b09d7926754e2ec37f3ed0d2cb4d34f5d3d: 2/2 Fix-/Testblobs main-identisch (102fcc75df300d28c2955f993308a7464362d462, 57f069fc8cbbb630344267bc49fc1f62cfa9891e). [Codex-Nachweis](https://github.com/maik3531/Magnolie-Organizer/issues/275#issuecomment-8137224411): 6/40 → 40/40 simulierte Antworten, laut Codex auch native Windows-.NET-Ausführung. Keine eigene erneute Ausführung, kein echtes Konto/Provider-/Paketnachweis.
- #691 Fix a2db1de57564ebc9d632e654f810f88900460379 und #128 Testübernahme 7fbeb53a8a35265d3beac46d5c01edf3da35c37a sind main-Vorfahren (1022/0 bzw. 78/0). Keine doppelte Anwendung.

Nächster freier Schritt: #302 nach frischer Koordination einen tatsächlich erreichbaren, bestehenden Produktablauf für die geschützte Wiederherstellung und seine native Testanbindung bestimmen. Falls produktive Implementierung nicht frei bzw. nur private/native Abnahme möglich, nächstes freies Issue nach Erstellung (u.a. #306 native Restgrenzen prüfen). Nicht erneut ausschließlich bestehende Writer-Unit-/Projektionsproben ausführen. Kein Merge, Release, Paketinstallation, neue Issueanlage oder Pause.
