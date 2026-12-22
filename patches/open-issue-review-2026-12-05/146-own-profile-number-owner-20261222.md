# #146 – Telefonstatus-Rufnummer an tatsächlichen Eigenprofil-Eigentümer binden

22.12.2026. Main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0; Organizer v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Die zwei Funktionen `eigenesProfilNummerAnfordern` / `eigenesProfilNummerUebernehmen` sind in den vier vollständigen Quellblobs textidentisch (siehe JSON). Der normale Profilabruf besitzt bereits einen Profilobjekt-Vergleich; die getrennte Rufnummernanfrage bisher nicht.

## Reproduktion und Änderung

Anfrage A beim bisherigen Profil starten, Profil im selben Buch ersetzen (auch Neuanlage), verspätete Antwort A mit korrekter Gerätekennung/Fingerprint liefern. Vorher wird die Nummer in das neue Profil übernommen oder an den neuen Editor weitergereicht. Ein ausstehendes A blockiert außerdem einen neuen Buch-/Profilkontext bis zur Antwort oder bis zu 60 Sekunden. Der Kandidat speichert die Profilreferenz in der vorhandenen Anforderung, prüft dieselbe Referenz beim Empfang und verwirft veraltete Pending-Eigentümer vor der nächsten Anforderung. Die bestehende Sperr-, Request-ID-, Geräte-, Fingerprint- und 60-Sekunden-Prüfung bleibt erhalten. Alte Antworten können eine inzwischen gesendete Anfrage B nicht konsumieren. Kein zusätzlicher Timer/Transport, keine Änderung an Provideridentitäten, Berechtigungen, Geburtstag oder Aliasen.

## Ausgeführte Prüfungen

V8, tatsächliche zwei Funktionen direkt aus Linux/Windows main und Release; synthetische Brücke, Uhr, Editor und Merge-/Speicher-Doubles. Je Quellpfad **9/15 -> 15/15** (vier tatsächlich ausgeführte Vorher/Nachher-Paare, 36/60 -> 60/60). Sechs reproduzierte Sollverletzungen pro Quellpfad. Vollständige Kandidaten viermal per JS-Syntaxkompilierung geprüft; eindeutiger Hunk-Kontext und exakte Rückrekonstruktion aller vier Originaltexte. Keine Ausführung der vollständigen Webanwendung; Merge-/SaveACK-/DOM-/Native-/Transportprüfung nicht abgedeckt. Keine vollständige Git-Anwendung, lokaler Git-DNS-Fehler. Das neue eigenständige Node-Testskript ist Bestandteil des Produktpatches und verwendet dieselbe Probe; noch kein Node-/CI-Lauf. Die bereits gelieferten Geburtstag-/Cachepatches nicht erneut anwenden; gemeinsamer Git-Apply-Check noch nötig.

- [Einzelpatch](146-own-profile-number-owner-20261222.patch)
- [Quellgebundene Einzelergebnisse](146-own-profile-number-owner-20261222-results.json)

Nächster Schritt: tatsächliche Git-/CI-Anwendung beider Webroots mit vorhandener Eigenprofil-/Geburtstagssuite und neuer Rufnummernprobe; ggf. gemeinsam mit vorherigen #146-Patches prüfen. Die ausdrücklich bestätigte buchgebundene Quellen-/Aliasbindung und persönliche Erinnerungsprojektion bleiben offen. Keine Namensheuristik, keine zusätzliche allgemeine Kalenderzeile, keine Änderung an #153/#928/#1382/#1383. Kein main-Merge, kein Release.
