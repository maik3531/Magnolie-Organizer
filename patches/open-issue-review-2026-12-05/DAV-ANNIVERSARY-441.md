# #441 – Vorab-Schutz für typisierte Legacy-Jahrestage (08.12.2026)

Basis main e002438e3594f0102c76f7ca9370ab6602b55584, v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Originalskriptblobs 6156217d05807419231716e7e8bbea70be6b8a06 und d7ba4fe35bd69e484597151c8bbd1ad126caccba; Regressionstest 09599199fe043b25283f5b747ba5c2d4e0f9be36 auf beiden Pins. Vollständige Orchestrierungsmethode und relevante Parserklassifikation zwischen Pins identisch. #440 und #845 sind die abgegrenzten geschlossenen Vorgänger; #958 ist separat reserviert.

Der Parser erkennt ältere X-MAGNOLIE-TYP- und X-MAGNOLIE-TYPE-ID-Markierungen ebenfalls als Jahrestage; der bisherige Vorab-Guard erfasst nur den expliziten X-MAGNOLIE-JAHRESTAG-TYP bzw. den Nextcloud-BDAY-Fall. Das nachfolgende Kalender-Merge verarbeitet nur termine, kein eigenständiges Jahrestagsarray. Nicht-Geburtstags-Jahrestage haben keinen Kontaktgeburtstags-Cleanup-Pfad.

Der kleine Teilpatch erweitert nur die bestehende Sperre auf alle als Jahrestag gelieferten Nicht-Geburtstags-Typen. Kein neuer Fehlercode oder Dialog. Der bisherige Legacy-Geburtstags-Cleanup bleibt unberührt (keine Freigabe für beliebige ungebundene Legacy-Geburtstage). Normale wiederkehrende Termine und VTODOs werden nicht umklassifiziert. Gemischte Ressourcen werden bei erkanntem nicht unterstütztem Scope als Ganzes vor dem ersten Kalender-Schreibvorgang gesperrt. Keine ETag-/SaveACK-/Produkt-main-Änderung.

## Tatsächlich ausgeführt

Python 3.13.5, kontrollierter Methodenhost: originaler Guard aus beiden textidentischen Pins (ein Testlauf je Kandidat), synthetische Parser-Ergebnislisten und Provider-/Property-Doubles. Vorher 8/14 (Exit 1), danach 14/14 (Exit 0). Geprüft: fünf Legacy-Typen, gemischte Typen, expliziter und gefalteter Marker, Provider-BDAY, bisheriger Legacy-Birthday-Zweig, normale Jahresserie, VTODO, verschachtelter Marker. Kein Produktdatenverlust behauptet. Keine vollständige Parser-/Sync-Ausführung.

Reproduktion:
```sh
python 441-guard-probe.py 441-guard-source.py
python 441-guard-probe.py 441-guard-source.py --patched
```
Original lokale SHA-256: Guard-Snapshot 67a9812d91ff30f2bd673f3a72f72cbfb38bbe266dec1ebad09b9482fd52e65e; Probe f5226f6197e11bf68298d85162176fd08c62e316c1e657e22ddbf3afcb833333; Vorher c4ec2ebd3c66bbed8e338df23acc6f59d972f1756ef7353287549e1011db63ab; Nachher 37de7cbb6f96ac6844e2034889620b42ee6734484eb9ae6e07845411b769ed21. Guard aus Originaldatei erneut extrahiert und Probe/Logs zur dauerhaften Übergabe textuell übertragen.

## Noch offen

Neue 10 parametrisierten Vollprodukt-Pytest-Fälle im Patch (fünf Typen je allein/gemischter Ressource; zwei Kalender, keine PUT/DELETE und unveränderte lokale Daten). Nicht ausgeführt: lokaler Git-Zugang scheitert mit Could not resolve host: github.com; keine vollständige Checkout-/GTK-Umgebung. Beide Originaldateien per Connector vollständig textuell geprüft, exakter Vorwärts-/Rückwärtsvergleich des geänderten Guards und unveränderte Testbasis; kein echter git apply auf vollem Repository. Vollständiger typisierter Abgleich, Legacy-Geburtstage ohne belegte Kontaktbindung, Ressourcen-/UID-/ETag-/Baseline-/Tombstone-/SaveACK-Kette und native/Live-DAV-Abnahme bleiben offen. Keine vollständige Patchlieferung für #441; Schutz vor weiterer stiller Auslassung allein.
