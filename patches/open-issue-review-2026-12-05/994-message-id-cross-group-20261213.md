# #994 – eindeutige Nachrichtenidentitäten im Offline-Paketprüfer (13.12.2026)

Basis `9d54ea9104cf677b214f495597ee5487c278b55f`; Kandidat `26ac5c37aaf4d11b4d807c4877ab827e90c77635`; [Patch](https://github.com/maik3531/Magnolie-Organizer/commit/26ac5c37aaf4d11b4d807c4877ab827e90c77635.patch), [PR #1189](https://github.com/maik3531/Magnolie-Organizer/pull/1189), [Fachübergabe](https://github.com/maik3531/Magnolie-Organizer/issues/994#issuecomment-7671750366). Offener [Reviewbefund #1007](https://github.com/maik3531/Magnolie-Organizer/pull/1007#discussion_r4893517235), keine zusätzliche Fachissue-Neuanlage.

## Reproduktion und Änderung

Die bisherigen Eindeutigkeitschecks erfassen jeweils die drei Transfer-IDs (Offer/Accept/SAVED) oder die vier Notes-Quellsteuerungs-IDs. Zwischen beiden Mengen bleiben Kollisionen unbeanstandet; beispielsweise kann das END-Ergebnis dieselbe ID wie das ursprüngliche Offer haben. Die gemeinsame Liste wird jetzt innerhalb eines Transfers vollständig auf Eindeutigkeit geprüft. Keine neue globale sessionübergreifende ID-Regel, kein Protokoll-, Berechtigungs- oder Produktpfadwechsel. Für die drei Transfernachrichten allein bleibt die Prüfung aktiv; fehlender Source-END bleibt weiterhin als fehlender nativer Nachweis ausgewiesen.

## Prüfbindung

- Produktblob 0c659226a002037097f81023529d1890e345c4ef → 20cca8de903012466e9ed06d0b995b3ae9b388fa; Testblob 57aff4d741ced9a06c0eb094cfed67f58aa1f62a → fcc624f31abd4805cdcf79d1c223729deca2cf2a; Dateimodus 100644 unverändert.
- Fünf Kontexthunks (4+1) auf den vollständigen GitHub-Texten vorwärts exakt angewandt und rückwärts beide Originaltexte exakt rekonstruiert. Lokale Git-DNS-Auflösung fehlgeschlagen; kein lokales git apply behauptet.
- Lokale Python-Methodenprobe: ausgeführte, textgleich kopierte Methode verify_source_end, Parser/Dateileser synthetisch; FNV1a der 2461/2541 Bytes unabhängig aus GitHub-Quelltext 6f53dfcd/f9905511 bestätigt. SHA-256 der lokalen Methodentexte c6ff673cbb3d2507e9b740ef2e3161a3e4ca7da641be9c4c76d3777fa85bc0f2 und 5d4bac68cb003232cf4db0e52859a6b311a6ce7e4f1bdc50544eba6468aa0b75. 0/12 → 12/12 Kreuzgruppen-Kollisionsablehnungen; je gültiger und gruppeninterner negativer Kontrollfall bestanden. Kein vollständiger Vorher-Lauf des Paketprüfers.
- Regulärer [Originaljob](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49106498351/job/151056218177) auf synthetischem PR-Merge `5f948927c195a609f310e498656409d58b97e5d9`: `python3 -B -m unittest discover -s tools -p 'test_notes_webcam_package_*.py' -v`, 53 Tests, 3,514 s, OK. Der neue Test test_source_messages_cannot_reuse_transfer_message_ids führt 3×4 negative Subtests mit realen Prüfer-/Fixturepfaden aus, darunter korrelierte Request/Result-Paare. 12 sind Subtests, nicht zusätzlich 12 unittest-Methoden.
- [Branch-Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49106361198) und [PR-Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49106498403) je 2/2 erfolgreich.

## Grenzen und Fortsetzung

Nur Offline-Belegkonsistenz; native Akzeptanz bleibt bewusst blocked. Keine APK, kein Gerät, kein installiertes Paket, kein physischer Transfer geprüft. Vorhandener native Collector fehlt weiterhin. Eigene Teilreservierung 7671709500 beendet. Draft-PR wurde gezielt zum bestehenden regulären Workflow angelegt, nicht zur eigenen main-Übernahme. Nächste unabhängige hochpriorisierte Aufgabe nach Zuständigkeitsabgleich; #994 Native Collector gesondert. Keine Veröffentlichung.
