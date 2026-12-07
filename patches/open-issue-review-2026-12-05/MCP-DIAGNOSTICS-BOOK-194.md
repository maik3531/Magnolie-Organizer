# #194 – Notes-Diagnose: Buch-/Restorebindung bis zur MCP-Auslieferung

Datum 07.12.2026. P1-Teilbefund im P2-Sammelumfang. Quelle: #194, bestehender Entwicklerdiagnosepfad; Reservierung [7480880911](https://github.com/maik3531/Magnolie-Organizer/issues/194#issuecomment-7480880911).

## Reproduktion und Korrektur

Der bestehende `notes_diagnostics_read` prüft den verbundenen eigenen Telefonpeer, den Fingerprint und Entwicklermodus sowohl beim korrelierten Rückruf als auch vor Ausgabe. Das gestartete Buch und seine `syncEpoch` fehlen in beiden Prüfungen. Die tatsächlichen Frontends ersetzen DATEN beim Laden/Entsperren und Restore; auch die MCP-Restore-Übernahme ersetzt DATEN. Bei einem im Webfrontend simulierten Buch-/Epochwechsel bei gleichem Peer und eingeschaltetem Entwicklermodus kann die alte Diagnose inklusive synthetischem Crashbericht ausgegeben werden. Ein solcher Wechsel unmittelbar nach Rückruf, vor der abschließenden MCP-Autorisierung, hat denselben Effekt.

Der enge Patch bindet Buchobjekt und Wiederherstellungsepoche am Start und verlangt beides bei Rückruf und zweiter Autorisierung. Er benutzt das in `mcpKontaktGruppenDiagnose` bereits vorhandene Identitätsmuster, erweitert keine native Fähigkeit, Pairing-, Debug- oder Zugriffsbefugnis. Keine neuen UI-Bestätigungen, keine Datenmutation. Eine Ersetzung des Buchobjekts durch eine andere Normalisierung kann den lesenden Vorgang ebenfalls konservativ abbrechen; eine normale Änderung am selben Objekt ohne Epochwechsel bleibt zulässig. Keine Aussage über native Sicherheitslücke oder tatsächlich abgeflossene Nutzerdaten.

## Quellbindung und ausgeführte Regression

| Plattform | Pin | JS-Blob | Vorher | Nachher |
|---|---|---|---:|---:|
| Linux | e002438e3594f0102c76f7ca9370ab6602b55584 | 3f2420aaedaf2c09973a8ae5ed0c4ce3ad7f587e | 14/18 | 18/18 |
| Linux | a70e3f2ee2cdaf3480757d9c871b3ac7f060820b | f61b99afa2011f57b0d504378ef008bb3cbe2bd3 | 14/18 | 18/18 |
| Windows | e002438e3594f0102c76f7ca9370ab6602b55584 | 78b24898c9c254d19c5447cb1540ac8a271a9031 | 14/18 | 18/18 |
| Windows | a70e3f2ee2cdaf3480757d9c871b3ac7f060820b | 234660842c215f55f3374da28e3821bf12de8b7f | 14/18 | 18/18 |

Protokollcore (beide Plattformen und Pins zuvor abgeglichen): `48fa4a2c67243fd8a6606128479d4cbc64e842b9`. Vollständiges Produktprotokollmodul mit echtem JSON-RPC-Dispatch, Eingabe-/Ausgabeschema, produktiver Autorisierung aus App.mcpRequest, tatsächlicher Toolbeschreibung, mcpNotesDiagnose, mcpNativeAntwort und entwicklerDiagnoseQuelle. Nur dieses Tool registriert; simulierte Buch-/Bridge-/Timer-/AbortController-/Kopier-/UUID-Abhängigkeiten. 18 Bedingungen je Pin, also 56/72 vorher und 72/72 nachher; vier Fehler je Pin. V8-Harness zweimal tatsächlich ausgeführt. Tests prüfen auch normale Bearbeitung, falschen Request/Callback/Peer, Widerruf des lokalen Entwicklermodus, Lock, native Fehlermeldung, Abbruch, keine Speicherung und Cleanup. Keine native Nutzerdaten/Telefonaktion; alle Daten synthetisch.

[Reproduktionsskript](194-diagnostics-book-probe.cjs) und [Ergebnisse](194-diagnostics-book-results.json). Node-CLI-Wrapper geschrieben, nicht separat unter Node ausgeführt. Einzelpatch [194-diagnostics-book.patch](194-diagnostics-book.patch), vorwärts/rückwärts am vollständigen Text aller vier Quellstände eindeutig geprüft; keine tatsächliche Git-Anwendung, kein Vollmodul-/DOM-/native Socket-/Handset-/Paket-/CI-Lauf. Die simulierten Buchwechsel belegen den Frontendpfad, nicht das Fortbestehen einer nativen Session über einen realen Profilwechsel. Native Wiederherstellungs-/Lock-/Sitzungsabnahme offen. Auch die native Rechte-/Geräteprüfung ist nicht Gegenstand dieses Patches.

## Rest #194

Der gemeinsame Dokumentationshandoff #192/#194 ist schon in 7c8267bd integriert; Coverage-Blob 336f03692bc556b4e688d2f78fc1a24a7e412ebf. Nicht erneut anwenden. Die vorhandenen Kontaktduplikat-, Wetter-/Medikamentensuche-, Entwickler-/Support- und Thunderbird-Aktionen sowie die tatsächlichen Kontakt-/Profiltransfers sind weiterhin einzeln gegen Handler/Freigaben zu prüfen und anzubinden. Der lesende Medienstatus ist kein Transferbeleg. Keine konkurrierende Arbeit an aktiven Medienumfängen. Kein Produkt-main-Merge, kein Release.
