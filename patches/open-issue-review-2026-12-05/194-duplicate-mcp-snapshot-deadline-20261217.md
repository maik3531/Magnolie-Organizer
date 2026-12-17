# #194 MCP-Snapshot: absolute bestehende 25-s-Frist (17.12.2026)

Basis main 075f4d883fa1d2cb565fdb4849927329a3e607bc; v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026). GitHub-REST-Release-Liste 17 Einträge frisch gelesen; Notes 1.0.22 @ notes-v1.0.22 / 0a3a981a7b9461c09794a171e6f2c204a41f0a6c, macOS/Tablet 1.0.1 bisher Beta. Öffentlicher Webabruf latest nicht verfügbar, Repository-API erfolgreich.

Die bereits vorhandene Funktion mcpMutationsSnapshot nutzt 25 s, überprüft die Frist jedoch nicht beim ACK oder vor einem nach SaveACK verspätet ausgeführten Snapshot-Dispatch. Bei verzögertem Timer kann ein ACK nach Frist als Erfolg gelten; bei synchronem Abbruch während der noch nicht zurückgekehrten Tokenvergabe kann trotzdem gesendet werden. Korrektur nutzt performance.now(), dieselbe Frist, aktuelle Signalprüfung vor Dispatch und beim Abschluss. Optionaler Dispatchguard in mitMutationsSnapshot; Standard-GUI-Aufrufer erhalten weiterhin dasselbe Verhalten. Keine native Operation nach bereits erfolgtem Dispatch aktiv abgebrochen, keine neue Toolregistrierung, kein GUI-Timeout. Früherer ACK-Typ-/Editor-Guard bleibt separat notwendig.

Tatsächlich ausgeführte V8-Hostprobe (synthetische monotone Uhr, Timer/Signal, Save und Bridge; tatsächliche zwei Funktionen und ACK-Callback aus vier Quellpins): 48/72 → 72/72. 
- magnolie-organizer/web/anwendung.js @ 075f4d88 (Blob 91a4ed9dbba538667502261f2ae2bfee12e3fe43): 12/18 → 18/18
- magnolie-organizer-windows/app/web/anwendung.js @ 075f4d88 (Blob 84e2792299cb809eb3be649b5939c35b79f4d5ad): 12/18 → 18/18
- magnolie-organizer/web/anwendung.js @ a70e3f2e (Blob f61b99afa2011f57b0d504378ef008bb3cbe2bd3): 12/18 → 18/18
- magnolie-organizer-windows/app/web/anwendung.js @ a70e3f2e (Blob 234660842c215f55f3374da28e3821bf12de8b7f): 12/18 → 18/18

Fehler je Pin: Grenz-/verspäteter positiver ACK, verspäteter negativer ACK, verspätete Save-Erfolgs-/Fehlerrückmeldung und synchroner Abbruch vor Tokenrückgabe. Nach Korrektur keine verspätete Sendung, kein Erfolg bei Fristüberschreitung, keine offenen Token/Timer/Listener in den 18 geprüften Fällen. GUI-Kontrollfälle nach 60 s unverändert. Vier vollständige JS-Parserprüfungen und vier exakte Vor-/Rückrekonstruktionen bestanden; Patch besteht aus vier eindeutigen Vollfunktionshunks auf main. Keine tatsächliche Git-Apply-/DOM-/IPC-/C#-/Geräte-/Paket-/CI-Abnahme. Kein realer Datenverlust oder realer nativer Timeout nachgewiesen. Separate GUI-Pending-Langzeitbereinigung und vollständige Dubletten-MCP-Anbindung noch offen. #128/#691 weiterhin offen, Abschlussbedingung nicht erreicht.

Nachprüfung des Diff-Formats: anfängliche Null-Kontext-Hunks sind für normales git apply ungeeignet; endgültige Fassung enthält je drei unveränderte Kontextzeilen vor/nach jedem Hunk, alle vier Vollkontexte eindeutig auf der gepinnten Basis. Keine Codeänderung gegenüber der ausgeführten Probe.
