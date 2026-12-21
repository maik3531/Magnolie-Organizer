# #153 – abgelaufene GUI-Freigabe darf durch Ereignispoll nicht wiederaufleben (21.12.2026)

Basis main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0; Organizer/Handbuch v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026), Notes 1.0.22 in v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a; Mac/Tablet 1.0.1 Beta im v2.0.34-Release. Eigene Teilreservierung 7927877124. Bestehendes #153 umfasst bereits Ablauf der Eingabefreigabe; kein neues Issue.

Befund: poll_events verlängert abgelaufenen Abonnenten und entfernt dessen Buchbindung, übernimmt aber alte Sichtbarkeit/Bereitschaft. Falls die abgelaufene Zeile noch nicht von einer anderen Abfrage bereinigt wurde, kann ein reiner Poll eine nicht mehr gültige Freigabe zurückbringen. Release und main haben unterschiedliche Lease-Strukturen, beide zeigen den Fehler. Main-Patch löscht die alten Flags bei Ablauf, erfasst die monotone Zeit einmal, erhält aktive Flags und unprivilegierte Wiederanmeldung. Keine Änderung der expliziten Statusoperationen, kein Presenter-Capability. Der Release-Pfad mit PID-Bindung ist nicht Bestandteil des Main-Patches; eine eigene Backportprüfung wäre nötig. Kein Nachweis einer vollständigen nicht wiederbelebbaren Presenter-Generation.

Lokale Ausführung: Python probe.py, 4 unittest-Gruppen bestanden. 12 Baseline-Teilfälle zeigen die unerwünschte Wiederbelebung (6 je Quellstand), 8 Kandidatenteilfälle prüfen Ablauf/Grenzzeit mit allen Flagkombinationen; 8 aktive Kontrollfälle und 2 fehlende Leases. Synthetischer Host/Uhr, tatsächliche kopierte Dispatch-Ausschnitte; Main 764 ASCII-Zeichen, FNV-1a32 08dac9db, Release 1045 Zeichen, 2aee0996, jeweils lokal und frisch aus GitHub abgeglichen. SHA-256 siehe probe.log. Kandidatenausschnitt FNV 160a06b5. Beide Patchkontexte an vollständigen Main-Dateien eindeutig, exakte Rückrekonstruktion geprüft. Lokales Git ls-remote DNS-Fehler; AF_UNIX-Socket-Erzeugung lokal erfolgreich, aber kein vollständiger Checkout. Neuer parametrischer echter IPC-Test im Patch vorbereitet, NICHT ausgeführt. Kein vollständiger Socket-/Proxy-/GUI-/Gerätenachweis, keine native Paketabnahme.

SHA-256:
- 153-gui-poll-expiry.patch: e45cf4a5666f28683373dac5f9e217a9d633e95c2a828ef8130459d2fe246839
- probe.py: 8c11b627babfe3e8677bfd727f6e5e01544ece4a7a4a74144186f2cc9da45287
- probe.log: 431fd6d6c3f32b079416d378a01454963537e50a054018660af6a4f8bbb1b302

Nächster Schritt: tatsächliche Git-Anwendung und test_hintergrunddienst.py im isolierten vollständigen Kandidaten ausführen; explizite GUI-Wiederanmeldung und veraltete Proxy-Refreshs gesondert absichern. Erst dann echte Presenter-Zielregistrierung mit nicht wiederbelebbarer Generation und Worker-/Pin-Kette. Windows #951 nicht doppeln; kein Produkt-main-Merge oder Release. Abschluss/Pause nicht erreicht.
