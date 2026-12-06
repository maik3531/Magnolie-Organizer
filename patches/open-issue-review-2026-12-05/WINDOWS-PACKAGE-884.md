# #884 – Windows-Paketabnahme und getrennte Werkzeugprüfung (06.12.2026)

## Basis und Koordination
- Aktueller main `9655e347355384fc30429ccccb41bded9f43ddbd`, Release `v2.0.34` @ `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. Keine offenen PRs. Vollständiger Thread #884 (33 Kommentare vor eigener Ergänzung), #113 und jüngste Übergaben gelesen. Einmalig genehmigter nativer Direct-Lauf abgeschlossen; keine neue VM oder Installation, keine eigene Implementierungsreservierung.
- [Eigener Issue-Abgleich](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7454468898), [Codex Direct-Bericht](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7434238267), [historischer Assistenten-FEHLER](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7431086418), [Assistentenpatch](https://github.com/maik3531/Magnolie-Organizer/commit/808ca5e4176ed3e33bae824f7b13c07d2819ebe3), [Store-Stand](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7446985493).

## Direkte Release-Bindung
GitHub [Release v2.0.34](https://github.com/maik3531/Magnolie-Organizer/releases/tag/v2.0.34), API-Assetmetadaten, veröffentlicht 05.12.2026 10:18:36 UTC:

| Asset | Bytes | SHA-256 laut API | Gleich Codex-Bericht |
|---|---:|---|---|
| Setup x64 | 177094691 | b328140b4fee65aebc51d9d63e7b599d0d15db668953d3958845b28174b55895 | Ja |
| Portable x64 | 257357696 | c0fdfdefeec08a478c579ec71a561f71222bf524965c681739cda1f76bc591a1 | Ja |
| Source ZIP | 27768173 | a96268e13dbaf615493dca0626d5103d13369a93403f94bd92710c00f6ad4369 | Nicht Gegenstand des genannten nativen Berichts |

Die beiden Digests binden den gezielten Bediennachweis laut Codex an die veröffentlichten Assets, ersetzen kein unabhängiges Rücklesen der Binärbytes. Der im Bericht genannte Paketquellpin 1db2138daf0fc528d693de877e0d83c48000b5fe liefert API 422; keine Gleichsetzung mit dem Tag-Commit. Kein eigener nativer Lauf. Codex meldet Start/Schluss, kalenderbezogene Anzeige, Motive, Bedienelemente, Einstellungen, Handbuch. Store-Signatur/Installation nicht daraus ableiten.

## Quell- und Patchbefund
Beide rekursiven Git-Trees vollständig (truncated=false). Release-Tree enthält weder tests/gui-preflight noch tests/package-acceptance; main enthält Preflight, Vertragsdatei, acht Test-/Werkzeugblobs und CI-Belege, jedoch keine package-acceptance-Dateien. Die tatsächlichen Main-Dateien wurden gelesen:

| Datei | Git-Blob main |
|---|---|
| contracts/windows-gui-preflight-884.md | 36771e9cdcd8c7fc3994b0e777107a8441d74f69 |
| tests/gui-preflight/GuiPreflightCommand.cs | 5bee63754a35124f17e73add267f5af6c715ccf3 |
| tests/gui-preflight/Program.cs | 03038d1405be3891ea161f6af3fd5f31f81c6529 |
| tests/gui-preflight/WindowsDesktopProbe.cs | aeeff5f898f50502bb3e583cb5fc1c10003866fb |
| tests/gui-preflight/GuiPreflightPolicy.cs | 76d48e27508f41e74ca63dba9b8f09fe32d7bc0d |
| build/Build.ps1 | 488d5323fc36128ac0c511b39152aa8d8c0c7cd8 |

Release Build.ps1 blob cce56ba400cfc87c743650f2bdc583246bc474ab ruft direkt --ui-self-test; main ruft dotnet run GuiPreflight mit --report und --run auf. Der separate Prüfer misst tatsächliche Clientfläche nach HWND-Erzeugung, Session/Interaktivität und Arbeitsfläche. Mindestfläche 1200×700; READY kein Produkt-PASS. Historischen Vorprüfungspatch nicht erneut anwenden.

Assistent 808ca5e4 (Basis 3f6d9300…) enthält zehn hinzugefügte Dateien sowie eine historische ARBEITSSTAND-Änderung. README/VERIFICATION und Kandidatenvertrag lesen; Kandidatenmanifest blob 759b1e72f8aba44e0b93fbb3cfc66c68a92b7d2b bindet ausschließlich 2.0.31, 695 portable Dateien. Einstieg blob d2ea4cd4927503a955169179c66bbbfc4b02a353. Die frühere 78/78 + 24/24 synthetische Hostprüfung ist kein neuer Test. Der reale 2.0.31-Lauf meldete UI-Kind Exit 0, sechs Marker und test-completed, Wrapper blieb aktiv; Assistent FAIL. Der heutige C#-Code setzt test-completed erst nach Rückkehr des Kindläufers; Program.RunChild wartet auf Kindexit. Danach mögliche Wrapper-/Runtime-/Streamursache unbestätigt. Keine bloße Fristverlängerung oder Erlaubnis eines PASS bei lebendem Wrapper. Reproduktion getrennt von bereits erfolgreicher Direct-Bedienabnahme und ohne Wiederholung persönlicher PC-Proben. Vor einer späteren Nutzung aktuelle Paketidentitäten und Nutzdateizahl ermitteln; alte ARBEITSSTAND-Änderung nicht blind übernehmen. Kein vollständiger git apply, kein neuer Testlauf, kein Patch auf Verdacht. Status teilweise behoben, weitere native Abnahmen und Werkzeugfehler offen.
