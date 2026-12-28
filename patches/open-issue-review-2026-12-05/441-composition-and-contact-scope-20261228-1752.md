# #441 – Zusammensetzungsprüfung und Windows-Adressbuch-Scope, 28.12.2026

Basis main `fdb39887d4cf0b640c3944d376d3a30fb311c1e0`, sechs neue Commits gegenüber d2d8930e57ed8440850fba73a4f7ef89cb3b9815, keine der betroffenen #441-Dateien geändert. 17 Releaseobjekte erneut über die GitHub-API gelesen; Desktop und Handbuch 2.0.34 (v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b); Notes 1.0.22 (v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c); Mac/Tablet 1.0.1 Beta. Beide Seiten der offenen Issue-API 100+22, davon ein PR: 121 Fachissues/1 PR. Kein Abschluss. Die vorherige main-Basis ist Vorfahr (ahead 6/behind 0); #128/#691 nicht erneut anwenden. #113, #441, #278, #958 und Suchergebnisse zu Adressbuch/SaveACK gelesen; #958 ist bereits integriert, #278 bestehender Markernachweis, nicht doppeln.

## Tatsächlich ausgeführte gemeinsame Textprobe

Fünf unveränderte Diff-Dateien in derselben in-memory Probe auf die aktuellen Produkt- und Testtexte angewendet. Pro Hunk die Präimage-Zeilen und deklarierte Zeilenzahl geprüft, genau ein Vorkommen verlangt; danach alle Änderungen je Datei in umgekehrter Reihenfolge rückgängig gemacht und den vollständigen Text mit Original verglichen. Neue Dateien: erwartete Abwesenheit auf main (404) und deklarierte Zeilenzahl geprüft. Kein git apply, kein Build, kein Laufzeittest.

| Eingabe | Blob | Hunks |
| --- | --- | ---: |
| [Vorabguard](https://github.com/maik3531/Magnolie-Organizer/blob/528fcba4f86a24dbaf997d9937981a89c9814571/patches/review-441-identity-20261208/441-identity-guard-candidate.patch) | c73149af3622e49365c24181e612722471be8f76 | 4 |
| [Frontend](https://github.com/maik3531/Magnolie-Organizer/blob/66c020a100e6ab4f0f2438b310b8d959ca8cbc4c/patches/review-441-frontend-rebase-20261228/441-frontend-rebased.patch) | 7f52a7b06b92c6d0768c2748e7fc4973a1683bdc | 8 |
| [Linux SaveACK](https://github.com/maik3531/Magnolie-Organizer/blob/03b459c9de17f6cfc32e07ec4091437e5cdd96fa/patches/review-441-saveack-rebase-20261228/441-saveack-rebased.patch) | b180dbba33d462d12b64fec4bfdb943761d986ef | 3 |
| [Windows SaveACK](https://github.com/maik3531/Magnolie-Organizer/blob/1148ed7da3a42ea183dd6fde61af2bfbc31aff1b/patches/review-441-windows-saveack-20261228/441-windows-candidate.patch) | 6232719bb936c1a488d4c1327f1549eac354f86f | 2 |
| [Windows Regression](https://github.com/maik3531/Magnolie-Organizer/blob/1148ed7da3a42ea183dd6fde61af2bfbc31aff1b/patches/review-441-windows-saveack-20261228/441-windows-test.patch) | 421ed2dcef354dbb4f058beaf8e7401dea7ed69c | 1 |

**16/16 vorhandene Hunks eindeutig und gemeinsam anwendbar im Textmodell, 8/8 vorhandene Dateien vollständig textgleich nach Rücknahme; 2/2 neue Pfade fehlen erwartungsgemäß und ihre Zeilenzahlen stimmen.** Kein textlicher Konflikt zwischen Vorabguard und SaveACK im selben Linux-Host.

| Pfad | Originalblob | bestehende Hunks |
| --- | --- | ---: |
| magnolie-organizer/bin/magnolie-organizer | b926cc0c92b09127dcd741b17bff5a7ba60b3194 | 3 |
| magnolie-organizer/pruefungen/test_nextcloud_anniversary_scope.py | 09599199fe043b25283f5b747ba5c2d4e0f9be36 | 1 |
| magnolie-organizer/pruefungen/test_dav_birthday_cleanup.py | c421ad8e9bfdeccf92da80fa64da0ec2148e5d10 | 1 |
| magnolie-organizer/web/anwendung.js | 32e848493c4dbd57ddc3ac1ea4b333852346b56d | 3 |
| magnolie-organizer-windows/app/web/anwendung.js | 1981726b4cda20c3894bdad577d022cfc017fce5 | 3 |
| magnolie-organizer-windows/tests/sync-calendar-identity.js | b6751323ad2d640b2961111eddb77e79bd11be5b | 2 |
| magnolie-organizer-windows/ContactSyncModels.cs | 0cfac31331110e7f6ebbda4953586260389b9213 | 2 |
| magnolie-organizer-windows/tests/SyncCommitProjectionTests.cs | 6f5f20c82b49257448377c58bfd2f658783c0772 | 1 |

Neue Testpfade: magnolie-organizer/pruefungen/test_nextcloud_birthday_identity.py (328 Zeilen), magnolie-organizer/pruefungen/test_nextcloud_anniversary_saveack.py (95 Zeilen).

## Konkreter Windows-Scope-Vertragsrest

Der frühere Hinweis, dass das completed-Payload keine explizite Kalenderwahl enthält, lässt sich jetzt bis zum tatsächlichen Request zurückverfolgen. [Windows-Webcode](https://github.com/maik3531/Magnolie-Organizer/blob/fdb39887d4cf0b640c3944d376d3a30fb311c1e0/magnolie-organizer-windows/app/web/anwendung.js#L37212-L37286): starteSync speichert die ursprüngliche wahl lokal in DATEN.syncAbgleichBasis und sendet wahl separat. daten enthält die ursprünglichen fünf Sammlungen und Metadaten, **nicht syncAbgleichBasis**. [Native Bridge](https://github.com/maik3531/Magnolie-Organizer/blob/fdb39887d4cf0b640c3944d376d3a30fb311c1e0/magnolie-organizer-windows/BridgeDispatcher.Sync.cs#L653-L750): source und calendarIds sind aus wahl bestimmt, native reconciliationBasis fällt beim normalen Request auf fünf Sammlungen zurück (kein wahl-Feld). SaveProgress übernimmt diese Basis. [Abschluss/Commit](https://github.com/maik3531/Magnolie-Organizer/blob/fdb39887d4cf0b640c3944d376d3a30fb311c1e0/magnolie-organizer-windows/BridgeDispatcher.Sync.cs#L907-L955): completed enthält die Basis, aber weder source noch calendarIds; CommitSynchronization ruft ContainsSavedResult vor Journal.Commit auf. Der Kontaktpfad verändert die Jahrestagssammlung nicht, die Kalenderiteration läuft nur bei calendarIds.Count > 0.

Der neue Frontend-Teilpatch bewahrt bei explizit leerer Kalenderwahl die lokale Jahrestagsliste auch bei mehrfach vorhandener Identität. Der Windows-Teilpatch prüft jedoch immer ReconcileAnniversaries und weist doppelte Schlüssel innerhalb einer Liste ab – selbst wenn kein Kalender ausgewählt war. Daraus folgt ein konkreter **statischer Integrationsverdacht**: korrekt bewahrte, unbeteiligte Altbestände könnten den nativen ACK blockieren; der bisherige 13-Fälle-Test deckt diesen realen Scope-Transport nicht ab. Auch Reihenfolge der unbeteiligten Termin-/Aufgaben-/Grabsteinlisten und später hinzugefügte lokale Zeilen sind zu prüfen. Dies ist noch keine ausgeführte C#-Reproduktion des Scope-Falls. Nicht aus unveränderten Sammlungen, Zeitstempeln oder fehlenden Cursorwerten eine ausdrückliche Kalenderwahl ableiten.

Nächster freier Schritt: nativen wirksamen Adressbuch-only-Scope aus der validierten Auswahl unveränderlich an die Transaktion binden, auch bei Resume/complete; fehlende Legacy-Auswahl nicht raten. Test zunächst vor einer Produktänderung: echte Requestform (wahl außerhalb daten, fallback-Basis), zwei unbeteiligte mehrdeutige Jahrestage, lokale Änderung/Löschung/Neuzugang und Reihenfolge, leere Kalenderauswahl; korrekter Commit erlaubt, jede vom Provider gelieferte unbeteiligte Änderung oder falscher dauerhafter Nachweis abgelehnt. Voller Kalender-Scope muss Mehrdeutigkeit weiterhin ablehnen; falsche/fehlende Scope-Bindung und alte Journale separat prüfen. Bestehende #278-Kontakt-/Marker-/Grabsteingrenzen nicht abschwächen. Linux erlaubt nur den schon geprüften Zusatz ungebundener Kontaktgeburtstage; Windows-Vertrag getrennt halten.

## Grenzen

Lokales git ls-remote endet mit "Could not resolve host: github.com"; lokales dotnet fehlt. GitHub-Connector funktioniert, Releases und Tags sowie gepinnte Quellen lesbar. Keine neuen CI-/C#-/Python-/GUI-/Live-DAV-Prüfungen in diesem Lauf; frühere getrennte Tests nicht als kombinierte Abnahme werten. Keine Produktänderung, kein neuer Patch, keine Veröffentlichung, kein Produkt-main-Merge. Kein neuer Fachissue nötig, bestehendes #441 deckt den Scope-Rest ab. Gesamtabschluss nicht erreicht. Neue bestätigte eigenständige Befunde gemäß 20.12.2026 nach Dubletten-/PR-/Codex-Prüfung zulässig; älteste freie nach ursprünglicher Erstellung, schwere Blocker begründet vorziehen.
