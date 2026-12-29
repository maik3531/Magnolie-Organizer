# #441: Linux-SaveACK-Gegenprobe rot – 29.12.2026 06:52 MEZ

Lesende, unabhängige Auswertung des bereits reservierten Testumfangs, keine konkurrierende Implementierung und kein neuer Testlauf. [Reservierung 8174782222](https://github.com/maik3531/Magnolie-Organizer/issues/441#issuecomment-8174782222) bleibt aktiv; vor Änderungen auf Übergabe/Freigabe prüfen.

[CI 52452534490 / Job 162261882174](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52452534490/job/162261882174) completed/failure @ [5e144e805f4b91f51b11ea2ee6ac58e9ab67c28c](https://github.com/maik3531/Magnolie-Organizer/commit/5e144e805f4b91f51b11ea2ee6ac58e9ab67c28c). Setup, Checkout, Abhängigkeiten erfolgreich; Schritt "Bind exact revision and execute regression" führte pytest tatsächlich aus. Commit fügt ausschließlich Workflow und magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py hinzu. **16 fehlgeschlagen, 2 bestanden**. [Guard 52452534308](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52452534308) completed/success.

- 10 erwartete Annahmen (je Termine/Aufgaben: unverändert, lokal editiert, lokal gelöscht, Reihenfolge gewechselt, zwei Löschmarken gleicher UID in getrennten Kalendern) wurden abgewiesen.
- 6 erwartete Ablehnungen (je Termine/Aufgaben: unerwartete Provideränderung, -löschung, -löschmarke) wurden fälschlich bestätigt; dabei wurde das Testjournal nach dem ACK entfernt. Test prüft die tatsächliche Fenster._sync_bestaetigen-Methode mit synthetischem Host, temporärer Buchdatei und realer Transaktionsjournaldatei; gespeicherte Buchbytes blieben unverändert. Zwei eindeutige UID-Kontrollfälle bestanden.
- Damit neue Regressionsergebnisse auf **Reviewkandidat**, kein Nachweis eines realen Provider-Datenverlusts oder einer installierten Release-Regression; Reproduktion auf main/Release und Korrektur mit gebundenem Kalender-Scope, erhaltener vollständiger Identität/Löschmarken und konsistentem Frontend-/SaveACK-Vertrag noch offen. Kein nachträgliches Scope-Upgrade für Altjournal. Keine Freigabe aus Guard-Erfolg ableiten.

Rohlogauszug (UTC):
```text
2026-12-29T04:57:13.7623027Z collecting ... collected 18 items
2026-12-29T04:57:13.7886117Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[unchanged-termine] FAILED [  5%]
2026-12-29T04:57:13.7962383Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[unchanged-aufgaben] FAILED [ 11%]
2026-12-29T04:57:13.8033637Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[edit-termine] FAILED [ 16%]
2026-12-29T04:57:13.8104262Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[edit-aufgaben] FAILED [ 22%]
2026-12-29T04:57:13.8178870Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[delete-termine] FAILED [ 27%]
2026-12-29T04:57:13.8253971Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[delete-aufgaben] FAILED [ 33%]
2026-12-29T04:57:13.8327578Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[reorder-termine] FAILED [ 38%]
2026-12-29T04:57:13.8400749Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[reorder-aufgaben] FAILED [ 44%]
2026-12-29T04:57:13.8488262Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-edit-termine] FAILED [ 50%]
2026-12-29T04:57:13.8565339Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-edit-aufgaben] FAILED [ 55%]
2026-12-29T04:57:13.8672480Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-delete-termine] FAILED [ 61%]
2026-12-29T04:57:13.8755284Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-delete-aufgaben] FAILED [ 66%]
2026-12-29T04:57:13.8830493Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[tombstones-termine] FAILED [ 72%]
2026-12-29T04:57:13.8917791Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[tombstones-aufgaben] FAILED [ 77%]
2026-12-29T04:57:13.9014116Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-tombstone-termine] FAILED [ 83%]
2026-12-29T04:57:13.9100795Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-tombstone-aufgaben] FAILED [ 88%]
2026-12-29T04:57:13.9153723Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[unique-control-termine] PASSED [ 94%]
2026-12-29T04:57:13.9229629Z magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[unique-control-aufgaben] PASSED [100%]
2026-12-29T04:57:13.9237542Z E   AssertionError: termine/unchanged: ACK=False, expected=True
2026-12-29T04:57:13.9243687Z E   AssertionError: aufgaben/unchanged: ACK=False, expected=True
2026-12-29T04:57:13.9247960Z E   AssertionError: termine/edit: ACK=False, expected=True
2026-12-29T04:57:13.9251274Z E   AssertionError: aufgaben/edit: ACK=False, expected=True
2026-12-29T04:57:13.9255267Z E   AssertionError: termine/delete: ACK=False, expected=True
2026-12-29T04:57:13.9258709Z E   AssertionError: aufgaben/delete: ACK=False, expected=True
2026-12-29T04:57:13.9262454Z E   AssertionError: termine/reorder: ACK=False, expected=True
2026-12-29T04:57:13.9266794Z E   AssertionError: aufgaben/reorder: ACK=False, expected=True
2026-12-29T04:57:13.9270277Z E   AssertionError: termine/remote-edit: ACK=True, expected=False
2026-12-29T04:57:13.9274437Z E   AssertionError: aufgaben/remote-edit: ACK=True, expected=False
2026-12-29T04:57:13.9278512Z E   AssertionError: termine/remote-delete: ACK=True, expected=False
2026-12-29T04:57:13.9282388Z E   AssertionError: aufgaben/remote-delete: ACK=True, expected=False
2026-12-29T04:57:13.9285785Z E   AssertionError: termine/tombstones: ACK=False, expected=True
2026-12-29T04:57:13.9289912Z E   AssertionError: aufgaben/tombstones: ACK=False, expected=True
2026-12-29T04:57:13.9293754Z E   AssertionError: termine/remote-tombstone: ACK=True, expected=False
2026-12-29T04:57:13.9297192Z E   AssertionError: aufgaben/remote-tombstone: ACK=True, expected=False
2026-12-29T04:57:13.9300137Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[unchanged-termine] - AssertionError: termine/unchanged: ACK=False, expected=True
2026-12-29T04:57:13.9302411Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[unchanged-aufgaben] - AssertionError: aufgaben/unchanged: ACK=False, expected=True
2026-12-29T04:57:13.9304976Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[edit-termine] - AssertionError: termine/edit: ACK=False, expected=True
2026-12-29T04:57:13.9307696Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[edit-aufgaben] - AssertionError: aufgaben/edit: ACK=False, expected=True
2026-12-29T04:57:13.9309734Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[delete-termine] - AssertionError: termine/delete: ACK=False, expected=True
2026-12-29T04:57:13.9312453Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[delete-aufgaben] - AssertionError: aufgaben/delete: ACK=False, expected=True
2026-12-29T04:57:13.9314812Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[reorder-termine] - AssertionError: termine/reorder: ACK=False, expected=True
2026-12-29T04:57:13.9317625Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[reorder-aufgaben] - AssertionError: aufgaben/reorder: ACK=False, expected=True
2026-12-29T04:57:13.9319694Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-edit-termine] - AssertionError: termine/remote-edit: ACK=True, expected=False
2026-12-29T04:57:13.9322447Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-edit-aufgaben] - AssertionError: aufgaben/remote-edit: ACK=True, expected=False
2026-12-29T04:57:13.9325087Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-delete-termine] - AssertionError: termine/remote-delete: ACK=True, expected=False
2026-12-29T04:57:13.9327401Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-delete-aufgaben] - AssertionError: aufgaben/remote-delete: ACK=True, expected=False
2026-12-29T04:57:13.9330315Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[tombstones-termine] - AssertionError: termine/tombstones: ACK=False, expected=True
2026-12-29T04:57:13.9332240Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[tombstones-aufgaben] - AssertionError: aufgaben/tombstones: ACK=False, expected=True
2026-12-29T04:57:13.9335413Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-tombstone-termine] - AssertionError: termine/remote-tombstone: ACK=True, expected=False
2026-12-29T04:57:13.9337502Z FAILED magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py::test_addressbook_only_calendar_saveack[remote-tombstone-aufgaben] - AssertionError: aufgaben/remote-tombstone: ACK=True, expected=False
2026-12-29T04:57:13.9339490Z ========================= 16 failed, 2 passed in 2.20s =========================
2026-12-29T04:57:14.0028742Z ##[error]Process completed with exit code 1.
```

Frisch abgefragter Main cc711742ab63619600e872df00e6858267bc000c (ein Fast-forward-Commit seit 8398f48c; u.a. Abfall-Ausnahmedatumsbeschriftung in beiden Frontends, Kataloge und Tests; gemeinsame Frontend-Dateien bei neuer Integration fachlich abgleichen). 17 GitHub-Releaseobjekte, keine neue Veröffentlichung: Desktop/Handbuch v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026), Notes 1.0.22 in v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c; macOS/Tablet 1.0.1 Beta im v2.0.34-Release. Offene REST-Objekte 100+21: 120 Fachissues und PR #1351, ein Fachissue weniger als zuvor, keine eigene Schließung. #128/#691 frühere Fixes 17f9a79c/a2db1de5 weiterhin main-Vorfahren (ahead 1103/1104, behind 0). Lokaler Git-Zugriff: DNS-Auflösung github.com fehlgeschlagen, API/CI lesend verfügbar.

Nächster Schritt: aktive Reservierung respektieren, Ergebnis/Korrektur nach Übergabe abgleichen, danach typisierten DAV-Adapter prüfen; #278/#958 nicht doppeln. Kein Produktpatch, kein Main-Merge, kein Release, Abschlussbedingung nicht erreicht. Neue bestätigte eigenständige Befunde gemäß 20.12.2026 nach Dubletten-/PR-/Codex-Prüfung zulässig; älteste freie nach Erstellungsdatum, schwere Blocker begründet vorziehen.
