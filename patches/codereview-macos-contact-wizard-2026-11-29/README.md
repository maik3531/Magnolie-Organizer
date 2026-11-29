# #785 – Mac-Kontaktassistent (Teilpatch)

Basis `dc393aa55abcaf7c53050f1cb50d5ccaa457fbe3`; bei Veröffentlichung main `fd28d700603af51fb9d41bfde6e40077cb674f05`, alle drei betroffenen Quellblobs identisch: Projektionsblob `44cca81df74d6bb9dfa04dfe29a45e451262a4b8`, Desktop-JS `d5ec6a37e637baed7c7a4f0d5f5b60683fa7255b`, nativer Kontaktstarter `9e15222e48268af72da74b5af0e612b0891a3cb0`.

Der geerbte Kontaktassistent bietet Evolution/Thunderbird an, obwohl Mac `import_lokal` nicht implementiert. Die alte Online-Auswahl schreibt eine Desktop-UID und beimStart vor dem eigentlichen Mac-Systemquellenabgleich. Der Mac-only-Projektionspatch bietet die vorhandene Apple-Kontaktkopie und vCard an, leitet dauerhafte Einrichtung ausschließlich zur vorhandenen Sync-Seite und entfernt den redundanten Assistenten-eigenen EDS-Statusabruf (EDS-Discovery an anderen Stellen bleibt unverändert). Vorhandene Setup-SaveACK- und native Starter-Sperre bleiben erhalten; keine neue Freigabe, kein neuer Provider, keine Änderung an Desktop/Tablet.

## Ausgeführt

Kontrollierter V8-Host mit exakt extrahiertem Original-Assistenten, dessen Setup-Abschluss/NACK und tatsächlichem nativen JavaScript-Starter: 6/17 Original, 17/17 Kandidat. DOM, Persistenz, native Sperre und Bridge sind Doubles. Vollständiges kanonisches JS mit diesem einzelnen Projektionsersatz kompiliert; exakter Vorwärts-/Rückwärts-Text-Hunk der Projektionsdatei. Kein vollständiger Python-Projektionsbau, kein JSDOM/AppKit/WKWebView, kein echter Kontaktzugriff oder SaveACK. Repro: Patch anwenden, `node audit_contact_wizard_785.cjs canonical.js project_ui.py system-contact-import.js`. Vorhandene Übersetzungsschlüssel wiederverwendet; native Sprachabnahme offen.

## Grenzen

Nur Kontakt-Ersteinrichtungsassistent; bereits übernommene Importseite nicht verändert. Tatsächliche lokale Quellen und Gesamtarchiv (Kennwort/Integrität/Recovery) bleiben Implementierungsrest. Keine Produkt-main-Übernahme.
