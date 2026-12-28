# #292 – Linux-Providerroute und Windows-EAS-Teilübernahmen (28.12.2026 01:52)

Basis des Quellenabgleichs f2e0e24b6beffd6a024e095be46d302dd3b5b781; vor Lieferung aktualisiert auf 88d3c0378273253700c505a60d4029a10a544630. Sechs neue Commits seit a6cac0c41. 17 Releaseobjekte erneut gelesen; v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a und notes-v1.0.22 0a3a981a7b9461c09794a171e6f2c204a41f0a6c als Einzelrefs bestätigt. Organizer/Handbuch 2.0.34, Notes 1.0.22, Mac/Tablet 1.0.1 Beta gemäß bisheriger Plattformzuordnung. Kein neuer Release-Eintrag. 100+22 offene API-Objekte, davon 121 Fachissues und 1 PR #1351, nach Erstellung aufsteigend; Einzelneubewertung bleibt offen. Kein neuer bestätigter Produktfehler.

## Eigener Linux-Abgleich

Datei magnolie-organizer/bin/magnolie-organizer: main Blob cbb41f3d7603e1cd42829ef77a175baa09101ba5 auch nach den letzten zwei Commits unverändert, Release-Blob d7ba4fe35bd69e484597151c8bbd1ad126caccba. Sieben vollständige Funktionsabschnitte bytegleich:
- eds_quellen (main 21549 / Release 20187)
- setup_internetkonten_status (21594 / 20232)
- _quelle (21710 / 20348)
- eds_kalender_client (21743 / 20381)
- eds_buch_client (22037 / 20646)
- sync_quellen_aufteilen (33967 / 32238)
- eds_events_lesen (21764 / 20402).

Aktiver Linux-Statuspfad _sync_status_arbeit (32529 ff.) liefert EDS, Nextcloud/generic DAV und Akonadi. Der Sync-Pfad (33200–33244) teilt DAV ab, behandelt Akonadi getrennt und übergibt andere UIDs an EDS. Die Kontakt- und Kalenderclients (33426–33488) lösen EDS/Akonadi auf; _quelle sucht exakte Registry-UID bzw. meldet fehlende Quelle. EAS-spezifische Bezeichner managed-eas, eas-source, ActiveSync und TbSync fehlen im vollständigen Hauptprogramm auf beiden Ständen. Das belegt keine generelle Nichtverfügbarkeit von Microsoft über andere Systemanbieter.

Tatsächlich ausgeführt: CPython, neun synthetische Klassifikationsfälle auf dem isolierten Originalkörper von sync_quellen_aufteilen. Der ausgeführte Funktionskörper einschließlich terminalem LF hat SHA-256 32f694221e6649e0341a06c7096e677196e26a416a6bac502a5fe1acac443634; nachträglich als exakt einmal vorkommende Zeichenfolge in beiden vollständigen Quellblobs verifiziert. 9/9 Beobachtungen: empty, eds, akonadi, nextcloud, generic-dav, eas-calendar, eas-book, mixed-eas-dav, mixed-eds-dav. EAS-UIDs fallen erwartungsgemäß in den bisherigen Nicht-DAV-Zweig; kein EAS-Supporttest. Ein Lauf, nicht zweimal gezählt. Keine produktive Ausführung, kein echtes Registry-Objekt, kein Provider-/SaveACK-/GUI-/Paketnachweis. Die EAS-UID wird vom bestehenden Katalog nicht angeboten; kein eigenständiger Fehler aus künstlicher Einspeisung abgeleitet.

Konkrete Konsequenz: einen eigenständigen Linux-Providerpfad mit expliziter EAS-Identität vor der EDS-Fallback-Verzweigung definieren, falls der verwaltete Anbieter tatsächlich verfügbar ist. Nicht durch Umbenennung in DAV/EDS-UID, nicht durch Annahme allgemeiner Schreibrechte. Lokalen Lesebestand vor/nach der Abfrage an Konto/Ordner/Revision binden; lokaler Cache ist keine vollständige Serverliste. Bestehende Quellenbindung und gespeicherte Daten bei Offline-/Teil-/Fehlerantwort erhalten. #156 betrifft bestehende native Systemprovider, #64 Aufgabenadapter; nicht als Duplikate schließen.

## Codex-Zwischenstände

247062e3941103da717f7d1e197a80a6ca3552d5 und 7f6921837e5d3a1fae9f8c719bb904739b79d28b liegen im Vergleich seit a6cac0c41 auf main. Drei Fix-/Test-/Paketierungsblobs aus 7f6921837 sind vollständig gleich zu f2e0e24b6: tbsync-managed.mjs e7b0303cd51184ee133eaba03f890f9f86264e18, managed-source-folders.js 394b658c7022a0a599ab055ebe67bca3c5ed8f00, account_runtime.py 442287515009a19e8216cff45d6c141bc1b0fc19; letzte zwei Commits verändern diese Pfade nicht. Codex berichtet 26 Bindungsfälle und 184 asynchrone Änderungsfälle (20 falsche Aufrufe, 24 falsche Bestätigungen zuvor; danach keine) in Kommentaren 8133852257/8134450441. Nicht selbst erneut ausgeführt.

98d04775c2ff2e7972a5092542425e1f449eab2e ist ebenfalls im Main-Vergleich; 88d3c037 dokumentiert ihn. Laut Kommentar 8134906185 fünf widersprüchliche Clientbestätigungen behoben, drei Prüfgruppen sowie synthetische Windows-DLL-Abnahme; Originalkonverter kann fehlerbedingt null Kontakte liefern, Kalendercache kann zeitlich begrenzt sein. Lokaler Leser nicht angeschlossen. Keine unabhängige Ausführung der Codex-Tests oder vollständige Datenabnahme in dieser Runde. Codex bestätigte zuvor separat die korrigierte Node-CLI-Probe des letzten Monitoringlaufs; keine zusätzliche eigene Abdeckung daraus.

Eigene Reservierung 8134884109 ausschließlich Linux-Abgleich, endet mit Übergabe. #273 reservierte Vorschau nicht doppeln; #128/#691 aktuelle Kommentare gelesen, keine erneute Patchanwendung. Nächster ältester freier Schritt nach frischer Koordination: die jetzt von Codex aktiv bearbeitete EAS-Daten-/Dauerbindungsimplementierung nicht parallel entwickeln; unabhängige Prüfung der vorhandenen Linux-Systemprovidergrenzen oder nächstes ältestes freies Issue mit tatsächlicher Lieferlücke wählen. Kein Produktpatch, kein main-Merge, kein Release, kein Abschluss/Pause.
