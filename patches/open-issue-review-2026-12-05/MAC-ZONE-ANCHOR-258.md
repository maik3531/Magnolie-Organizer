# #258 – macOS: lokale Zeitanker vor Änderung der Anzeigezone

07.12.2026; Produktbasis `b82cff8eb34cfdd4903ee2d8af20e3cbe69e1c96`, Release-Quellbasis `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b` (v2.0.34, Mac 1.0.1 Beta). #152 definiert die Erhaltung bestehender lokaler Zeiten vor Zonenwechsel. #258 ist das offene Fachissue; #121 ist allgemeine Portparität, #661/#680/#659 getrennte Zeitengine-/Paketnachweise. Keine neuen Issues oder main-Übernahme.

## Befund

Die auf beiden Pins textgleiche Mac-Ersetzung des regionalen Save-Handlers in `Magnolie-Organizer-macOS-Beta/tools/project_ui.py` sendet nach gewöhnlichem SaveACK die neue Zone ohne den Desktop-Anker. Der native Pfad `Sources/MacBeta/main.swift` (main Zeilen 940–947) validiert und merged die Regionalwerte direkt ins Buch. `Sources/BetaCore/RegionalSettings.swift` verändert dabei keine Termine. ICS-Export nutzt die gespeicherte Defaultzone (main main.swift 970–989); `ICalendarExport.swift` 414–451 verwendet für ungebundene Termine/Aufgaben den Darstellungskontext. Damit kann eine bisher ungebundene lokale 09:00 (Berlin) bei Wahl Tokyo als 09:00 Tokyo statt als alter Zeitpunkt interpretiert werden. Der genaue native Roundtrip ist noch nicht ausgeführt. Explizite UTC-, DATE-, floating- und TZID-Quellrepräsentationen dürfen nicht umgedeutet werden.

## Kandidat

Bei tatsächlicher Änderung des gespeicherten Zonenwerts vorhandenes `mitGeschlossenenEinstellungen` und `sichereZeitzonenVerankerung` verwenden. Letzteres prüft Editor/Modalzustand, plant die vorhandenen DTSTART/DUE-Anker, verlangt SaveACK und prüft Buchidentität/Sperre/Mutation vor Rückkehr. Erst danach native bisherige regionale Nachricht. Unveränderte Zone behält bisherigen SaveACK-Pfad. Keine neue Berechtigung, keine Standortabfrage. Keine Änderung der nativen Automatik, des Assistenten oder der anderen Ports. Fehler ohne Catch-Bindung, damit die Übersetzungsfunktion nicht verdeckt wird (#425).

## Tatsächlich ausgeführte Hostprobe

Original und Kandidat je main und Release: **10/20 → 20/20**. Die beiden Produktmethoden `zeitzonenVerankerungsPlan` und `sichereZeitzonenVerankerung` sowie der tatsächliche projizierte Handler wurden dynamisch ausgeführt. Kontrollierte Auswahl, SaveACK, Editor, Buchwechsel, Sperre, konkurrierende Datenänderung und native Bridge als Doubles. Zonenvalidierung/Zeitarithmetik und Wiederholungsauflösung sind Doubles (keine normative DST-Engine-Prüfung). Keine native WKWebView, Swift-Store, Dateireopen oder installierte Paketprüfung. Die 20 Bedingungen je Pin sind dieselben Fälle, keine 40 unabhängigen Szenarien. Ein erster Kandidat mit Catch-Bindung verdeckte die Übersetzungsfunktion und wurde verworfen; final ohne Bindung. Vollständige Quellen-Hunk-Vorwärts-/Rückwärtsprüfung auf beiden Pins bestanden; Git-DNS blockiert, kein echter Git-Apply gegen vollständigen Checkout. Testprogramm und JSON daneben.

Quellblobs (main / Release): Projektor `0a0bee675ae51dde1a0f8429448a35f9aaea2f62` / `5817e1ebf2811749b2ad6181a2d3b5ad0feb5e22`; Desktop-GUI `3f2420aaedaf2c09973a8ae5ed0c4ce3ad7f587e` / `f61b99afa2011f57b0d504378ef008bb3cbe2bd3`. Reproduktion lokal: `node patches/open-issue-review-2026-12-05/258-mac-zone-probe.cjs` im Repo mit beiden Git-Pins. Die Testquelle erzeugt denselben Kandidaten durch die beiden begrenzten Ersetzungen; gelieferter Patch besitzt genau dieselben Nachbilder.

## Verbleibend

Host-geprüfter Teilpatch; kein Abschluss von #258. Vollständigen Projektor bauen, generierte WKWebView tatsächlich mit ungebundenem Termin und fälliger Aufgabe, UTC/TZID/DATE/floating/Serien, echter SaveACK und kalter Wiederöffnung/ICS prüfen. Insbesondere das Wiederöffnen des Einstellungsdialogs vor nativem Regional-ACK, Abbruch/erneute Betätigung und native Guard-/Speicherfehler prüfen; bei Bedarf separate ACK-Fence ergänzen. Unveränderte Regionseinstellungen und 20 Sprachen prüfen. Desktop-UX/Handbuch/Anzeige im Assistenten laut früheren Codex-Kommentaren bereits umgesetzt. Mac deaktiviert native Management/Refresh absichtlich; Tablet unterdrückt Hintergrundrefresh, Management-/Regional-ACK und bewusste Auswahl bleiben getrennt. #258 bleibt offen; kein Produkt-main-Merge/Release.
