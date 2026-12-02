# #785 – Mac-Einstieg für native lokale Kopierimporte (Teilpatch)

Basis 6095910092d948c4ca7c15779621f9c4badb380b; Projektionsblob db385137c6c2065192c1226ce20488ded046a23e, Geräteimportblob 8bf525024753595c04b9e3844476c80c6604b363, Desktop-UI-Blob d5ec6a37e637baed7c7a4f0d5f5b60683fa7255b.

Die allgemeine Importseite (nicht die bereits korrigierte Geräteseite #784) bot Evolution, Thunderbird und Notes/Android an, obwohl `import_lokal` und `baum_stand` in BRIDGE-COVERAGE.md als unsupported geführt werden. Der archivierte Gesamtimport war aktiv, obwohl `gesamtarchiv_waehlen` nicht implementiert ist. Der Mac-only-Projektionshaken erhält fünf klassische Dateiaktionen und deren bisherige Registergrenzen. Er kennzeichnet das Gesamtarchiv ehrlich als nicht verfügbar, ohne einen Befehl zu senden. Die vorhandenen vier nativen Apple-Kopieraktionen werden mit exakt denselben bestehenden Guard-/SaveACK-Starterpfaden wie auf der Geräteseite angeboten. Keine neue Providerfreigabe, keine Kopplung, kein neuer Importparser; Desktop-/Tablet-Quellen unverändert. Bestehende EN/DE-Texte wiederverwendet; andere Mac-Sprachkataloge können weiterhin auf Englisch zurückfallen.

## Ausgeführt

Kontrollierter V8-Host mit tatsächlicher extrahierter kanonischer Importfunktion, tatsächlichem Projektionsersatz und Geräteimport-JavaScript: 5/33 Original, 33/33 Kandidat. DOM, SaveACK, Navigationsguard, native Starter und Dateiimport sind kontrollierte Doubles. Reproduktion: `node audit_import_entry_785.cjs /pfad/anwendung.js /pfad/project_ui.py /pfad/device-import-page.js [candidate]` (bei Original ohne candidate). Zwei Text-Hunks exakt vorwärts/rückwärts geprüft. Kein Python-Gesamtprojektionsbau, keine JSDOM-/native AppKit-/WKWebView-/Providerprüfung, kein echtes Speichern oder Importieren. Die vorhandene Host-Suite tests/device_import_page.mjs vor Übernahme ausführen; zusätzliche Prüfung der allgemeinen Importseite mit echten nativen Starterguards und Sprachen erforderlich.

## Grenzen

Nur die allgemeine Importseite. Mac-Ersteinrichtungs-/Kontaktassistent, tatsächlicher Thunderbird-/anderer lokaler Discovery-Vertrag, Gesamtarchiv (Kennwort/Integrität/Recovery), Paket-/native Quellabnahme bleiben offen; nicht als Gesamtissueabschluss zählen. Kein Produkt-main-Merge, keine Veröffentlichung.