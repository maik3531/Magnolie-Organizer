# #258 – Zeitzonenmanagement: erweiterte Einstellungen einklappen (Desktop-Teilpatch)

Basis `6e9b93c6e2ddcef081f77cfcd58c1743c7df8e28`. Beide Produkt-Dialogfunktionen sind bytegleich. Ausgangsbefund: Bereichsauswahl, automatische Erkennungsquelle, Ersatzzeitzone und Erkennungsaktion liegen auch im normalen Einstiegsdialog offen; beim Wechsel zu Kalender/Aufgaben verschwindet die eigene Modusauswahl. Der Einzelpatch trennt die normale Moduswahl/ggf. manuelle Zone von einem standardmäßig geschlossenen nativen `details`-Bereich mit der vorhandenen Übersetzung `Advanced`. Automatische Erkennungsquelle, Ersatzzeitzone, Bereichs-/Kontakt-/Kalender-/Aufgaben-/Sync-Sonderregeln bleiben erreichbar. Entwurf bleibt beim Wechsel erhalten. Keine neue Berechtigung, keine Änderung von TZIDs, bestehenden Defaults, Quellpriorität, CAS, Speichervorgängen oder Umrechnungen.

## Prüfungen

Tatsächlich ausgeführt im kontrollierten V8-DOM-Double-Host: je Linux/Windows 18/25 → 25/25. Die Probe führt die exakten extrahierten Produktdialogfunktionen einschließlich Ereignis- und Save-Callbacks aus; beide Quellblobs stehen in results.json. Keine echte WebView-/SaveACK-/native Abnahme. Save-Parameter (Revision, Modi, Quelle, Ersatzzeitzone, beide Anzeigepolicies) und Apply-Aufruf bleiben in der Probe gleich; Öffnen/Navigation löst keinen Schreib- oder Erkennungsaufruf aus. Die Diffoperationen rekonstruieren beide Richtungen des exakten Funktionsabschnitts. Vorhandener Sprachschlüssel `Advanced` als `Erweitert` in beiden deutschen PO-Katalogen und Windows-Webkatalog belegt. Die übrigen Sprachkataloge wurden nicht abschließend geprüft.

## Einpflege

`git apply --check timezone-disclosure-258.patch` auf der angegebenen Basis; danach anwenden und die Probe aus Repositorywurzel mit beiden Produktpfaden starten (Aufruf im Skript). Neuere Basis zuerst abgleichen. Keine Produkt-main-Übernahme in diesem Lauf.

## Grenzen / Rest

Dieser abgegrenzte UI-Teilpatch ist fertig, nicht der gesamte #258-Umfang. Native Tastatur-/Fokus-/Screenreaderbedienung, Browser-/WebView-Darstellung, 20 Sprachen, tatsächliche Persistenz, einfache Systemzeit-Einrichtung als bewusster Normalfall (bestehende Defaults und Erkennungsquellen hier absichtlich nicht geändert), Handbuch und ggf. Mac-/Tablet-Projektion bleiben zu prüfen. Keine Wiederholung bereits belegter IANA-/ICS-DST-Tests allein wegen der visuellen Änderung.
