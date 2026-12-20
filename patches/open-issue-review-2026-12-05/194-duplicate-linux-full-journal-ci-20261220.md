# #194 – Linux: vollständiger Wiederherstellungsjournal-Vertrag, 20.12.2026

Basis main `b46c9c3238e030b5c5a628ca3eb0c72bf4177b96`; Audit `e66bee28de29bff03c95e6f99bb75bfb8a56dfbd`. Release v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026), Notes notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c, Mac/Tablet 1.0.1 Beta. 17 Releases; 160 offene REST-Objekte, 16 PRs/144 Fachissues nach ursprünglichem Datum, keine vollständige Einzelneubewertung. #128/#691 offen, #912 geschlossen. Fachreservierung 7885432836, keine konkurrierende jüngere Reservierung sichtbar.

## Reproduzierbarer Kandidat

[Reviewcommit c89c89bd120a7600643a94449439723452d750dd](https://github.com/maik3531/Magnolie-Organizer/commit/c89c89bd120a7600643a94449439723452d750dd) direkt auf main; [Reviewzweig](https://github.com/maik3531/Magnolie-Organizer/tree/review/194-linux-exact-journal-20261220).
Beide schon gelieferten Linux-Teilpatches `194-duplicate-linux-exact-snapshot-20261220.patch` und `194-duplicate-linux-merge-encryption-20261220.patch` auf die vollständigen aktuellen Produktdateien angewandt: drei eindeutige Hunkkontexte jeweils exakt reversibel. Keine neue Produktkorrektur. Aus GitHub erneut gelesene Blobs:
- magnolie-organizer/bin/magnolie-organizer: f8749db3f2b9c9a306e7fbbd401f7011ee47ab58
- magnolie-organizer/pruefungen/test_wiederherstellungsjournal.py: 1e5b22ae32137c7c14b9b36e27d29379cdaeddcb

CI-only Workflow .github/workflows/review-194-linux-journal.yml (Blob b32a8265503037db861cabc4ee5ba8eeec46dcec) ausschließlich auf diesem Reviewzweig; nicht in Produktpatch übernehmen. Keine Veröffentlichung.

## Tatsächlich ausgeführte Prüfungen

[CI 50616578616](https://github.com/maik3531/Magnolie-Organizer/actions/runs/50616578616), [Originaljob 156184617989](https://github.com/maik3531/Magnolie-Organizer/actions/runs/50616578616/job/156184617989): completed/success. Vollständiges Originalprotokoll gelesen, 21.296 Zeichen. Checkout auf exakten Head, git diff --check HEAD^ HEAD, sha256sum, dann /usr/bin/python3 -B magnolie-organizer/pruefungen/test_wiederherstellungsjournal.py unter isoliertem HOME/XDG auf Ubuntu 24.04. Abhängigkeiten installiert, echte temporäre Archive, vollständiger Produktmodulimport. Originalbeleg:
```
2026-12-20T11:01:36.9725287Z c89c89bd120a7600643a94449439723452d750dd
2026-12-20T11:01:36.9927896Z 03b4564d020ef78fcb10018dc46c8bf719a3c9bead8a71f24b7275217fd91702  magnolie-organizer/bin/magnolie-organizer
2026-12-20T11:01:36.9929514Z 1c1aaf36827957c12c83d107e2d35f45d1f28d6ff41097be53cc5591e631191a  magnolie-organizer/pruefungen/test_wiederherstellungsjournal.py
2026-12-20T11:01:40.8066788Z Wiederherstellungsjournal-Vertrag: ok
```
Das vollständige bestehende Testprogramm einschließlich neuer Regression für beide Klartext-Altsicherungsgründe (pre-contact-merge und pre-contact), verschlüsselte Neusicherung, Wiederverwendung des passenden verschlüsselten Stands und Rückwechsel zu Klartext hat den abschließenden Erfolgsmarker erreicht. Keine separate Zahl von Assertionen behauptet. [Release storage guard 50616578532](https://github.com/maik3531/Magnolie-Organizer/actions/runs/50616578532): beide Jobs completed/success nach Jobstatus, keine zusätzliche Journalabnahme daraus abgeleitet.

## Grenzen / Fortsetzung

Lokales Git scheitert an DNS, lokale GI-Laufzeit fehlt; CI hat isolierten Linux-Hosttest ausgeführt, keine installierte GUI/IPC/Geräteabnahme. Vollständiges Journalprogramm prüft Writer/Reader; die echte Methode `_journal_snapshot` zusammen mit Primärdatei-/SaveACK-/Bridgepfad noch nicht durchgehend auf realen Archivdateien belegt. Eigene Teilreservierung nach Fachübergabe beenden. Nächster Schritt genau diese Kette (keine Wiederholung des unveränderten Volljournallaufs), dann JS-Abgleich auf aktuellem main und öffentliche ownergebundene MCP-Werkzeugregistrierung. Keine Übernahme nach Produkt-main, kein Release, Abschluss/Pause nicht erreicht. Neue bestätigte eigenständige Befunde gemäß 20.12. weiterhin zulässig.
