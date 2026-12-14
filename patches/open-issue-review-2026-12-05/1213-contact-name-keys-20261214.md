# 14.12.2026 – #1213 Kontakt-Dubletten / #919 Aktualitätsprüfung

Basis main `551e5f64c35245d341fbef74cc0d1a7e71abe2c5`, Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. 17 Releases und drei Tag-Refs gelesen. Notes 1.0.22 in v2.0.31 `3d3a968241b0abc693689f03de3ac16aecbdbd8a`, notes-v1.0.22 `0a3a981a7b9461c09794a171e6f2c204a41f0a6c`. Mac/Tablet 1.0.1 Beta, kein stabiler Portrelease belegt. F-Droid/Store keine neue unabhängige Kanalprüfung.

## #1213
Zwei synthetische Karten Nachname A|B / Vorname C und Nachname A / Vorname B|C mit unterschiedlichen E-Mails werden trotz unterschiedlicher IDs durch den identischen Namensschlüssel n:a|b|c gruppiert. Vierkartenfall vereinigt zwei unabhängige E-Mail-Gruppen. Tatsächlicher Normalisierer und Dublettenfinder, kein tatsächliches automatisches Löschen/kein persönlicher Datenverlust. Bestehende Vorschau/Bestätigung bleibt. Dublettenabgleich gegen #23, #566, #1165, #276, #1188, #912, offene/geschlossene Suchtreffer zu Kontakt-Dubletten, Feldgrenzen, Methoden und PRs: unabhängiger neuer Befund. Keine konkurrierenden reservierten Produktpfade geändert.

[Einzelpatch](https://github.com/maik3531/Magnolie-Organizer/commit/4fb74a1d8053a63bf736a0b2000324f769fbce86.patch) auf exakt main, Reviewzweig review/1213-contact-name-keys-20261214. Nur Namensschlüssel JSON-Tupel der unveränderten kanonisierten Felder, Ausschluss leerer Namen bleibt, Mail/Telefon/Transitivität/Mutation unverändert. Zwei Produktdateien und zwei Testdateien.
 
| Quellkopie | Vorher | Nachher | Originalblob |
|---|---:|---:|---|
| Linux Release | 7/14 | 14/14 | f61b99afa2011f57b0d504378ef008bb3cbe2bd3 |
| Windows Release | 7/14 | 14/14 | 234660842c215f55f3374da28e3821bf12de8b7f |
| Linux main | 7/14 | 14/14 | 02405db081f5221aa63aa41a4ce550f9e66de08d |
| Windows main | 7/14 | 14/14 | b7d016c7a121abe6c6f31d57ed02ae28700d9d41 |

V8-Hostadapter, vollständige Produkt-Webquellen ohne Startcode, UTC/Event-Doubles; tatsächliche Funktionen normalisiere/findeDubletten, kleine Adapter für Node fs/path/vm/assert. Negativfälle getrennte/reverse Namenspaare, führender/trailing Pipe, Pipe im Feld, vier Karten in getrennten Gruppen, Quote/Backslash. Kontrollen gleiche kanonische Namen, gleiches Literalpaar, leerer Name, echte Mail-/Telefondublette, Transitivität, unabhängige gewöhnliche Namen. 4/4 exakte Rückrekonstruktionen. Keine Node/JSDOM-/native Ausführung. Gesicherte und rückgelesene Lieferblobs:
- Linux 4f51bac17e7a5a4f9c595df2ce181c58c4bb4482
- Windows b9deef4c3cc5a1b1a7e43f4533c6889c0219311c
- Neuer Hosttest 25a2a4f5625532f2475e20cd895317a74640f348
- Erweiterter UI-Test 2336668d6a00dd91b6bdb4e71333eeba2477cd61 (Original b995ca3c23d3d379cfe3938ceb338f9408f23fdf). Vier alte Modi unverändert; name-boundary fordert exakten Hinweis, keine Vorschau/Snapshot und unveränderte Daten. Syntax/Rückrekonstruktion geprüft, reguläre Ausführung offen.
Keine separate SHA-256-Ermittlung des Diff; eindeutige Git-Commit-/Blobbindung. [Fachübergabe](https://github.com/maik3531/Magnolie-Organizer/issues/1213#issuecomment-7684127871) rückgelesen. Ergänzender [fremder Nur-Prüfbefund](https://github.com/maik3531/Magnolie-Organizer/issues/1213#issuecomment-7684130807) bestätigt Reproduktion in zehn Modulen einschließlich Mac/Tablet, nicht eigene Portabnahme. [Windows-CI](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49188614586) läuft, [Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49188614572) success. Eigene Implementierungsreservierung beendet, vor Folgearbeit neu koordinieren. Kein main-Merge, Release, Issue-Schluss.

## #919
[PR #1212](https://github.com/maik3531/Magnolie-Organizer/pull/1212) auf 0fd5676b02df50af5af5de4b5fa8ec8681779b9f; Testblob 4b11feb4d68d8550efecca492ece895454cee1af, Fixture 812669a04936bf561a36ecb4648616a1f0f65d31. Vorhandener enger #911-Patch ee06017e2a34fdfa02d49d2cf8254cb61bf4a382 in aac87e9e918176c03d66749f9afada4c9ab4df71. Neue Fixture mit tatsächlichem Hosttest/V8-Adapter auf vier Release/main-Desktopkopien: jeweils 0/4→4/4, insgesamt 0/16→16/16, 8 Hunks/4 exakte Rückrekonstruktionen. Kein neuer Patch, keine native Speicherung. [Fachnachtrag](https://github.com/maik3531/Magnolie-Organizer/issues/919#issuecomment-7684130822). Codex berichtet kumulativen Fix in e6b9d3fd/86ef7744 mit 56/56 je Desktop; #1212 meldet 24/24 inklusive Portprojektionen, nicht unabhängig wiederholt. Öffentlich weiter alter Stand, private Integration nicht duplizieren. #912/#917: beide alten Trennzeichenschlüssel in vier öffentlichen Desktopquellen erneut gelesen; vorhandenen Codex-Fix nicht duplizieren.

## Nächster Schritt
CI #1213 auswerten, ggf. konkretes Restproblem isoliert nach Koordination; nicht unveränderte Hosttests wiederholen. Gesamtliste bleibt offen. #128/#691 Threads neu gelesen, main unverändert, historische übernommene Patches nicht neu anwenden. Abschluss-/Pausenregel nicht erfüllt.
