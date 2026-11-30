# Prüfstand – regionaler Folgepatch #860

Stand 30. November 2026. **Noch keine endgültige Remote-CI-Abnahme dieser Fassung.**
Der vorherige erfolgreiche Vier-Job-Lauf 46312169927 prüfte den globalen Patch
vom 29. November und bescheinigt nicht diese Erweiterung.

Die neue CI bindet Patchbytes und jede angewendete Quelldatei in vier getrennten
Jobs. Compilerergebnisse für C#, Swift und Kotlin sowie Windows-Setup werden
erst nach einem tatsächlich abgeschlossenen Lauf ergänzt.

Lokale Quellenverifikationen und die unabhängige Produktgegenprüfung sind
unter `sources/*` und `INDEPENDENT-REVIEW.md` nachvollziehbar. Lokale Browser-
Modelltests benutzen den vollständigen Produktcode mit jsdom; sie sind keine
installierte native GUI-/Geräteabnahme. Lokale Linux-Sprachassets wurden für
diese Vorprüfung aus den unveränderten PO-Inhalten erzeugt; der CI-Lauf benutzt
den tatsächlichen gettext-Compiler und den vollständigen Handbuchschritt.

Die offene Abdeckungsinventur bleibt auch bei erfolgreichem endlichem CI-Lauf
offen. Aus positiven Terminen entsteht keine zusätzliche jährliche Lösch- oder
Ersetzungsberechtigung. Originale fremde Quellen-HTML/PDFs werden öffentlich
nicht verteilt; CI unterscheidet eine Fakten-/Metadatenprüfung von einer
erneuten Prüfung dieser privaten Originalbytes.
