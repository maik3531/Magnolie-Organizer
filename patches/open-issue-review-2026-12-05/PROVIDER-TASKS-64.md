# #64 – Google Tasks und Microsoft/EAS-Aufgabenadapter, 06.12.2026
P2 – weiterhin relevant, echte Aufgaben-Datenadapter fehlen; vorhandene VTODO- und EAS-Setup-Mechanismen erhalten. Keine Implementierungsreservierung sichtbar (#64 vor und nach lesendem Prüfumfang ohne Kommentare), keine offenen PRs. Geschlossenes #39 übergibt genau diesen Rest; #29 verbietet eigene OAuth-Registrierung, fremde Client-IDs und Tokenübernahme. Kein vollständiger Patch für diesen Rest im bisherigen Inventar.

## Quellenbindung
Main a85dd5c394a9097d9b8e688bddb8e187139c700b; v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a erneut über GitHub aufgelöst. README nennt Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 und Notes direkt 1.0.22. Vollständige Release-/Assetliste nicht neu verifiziert: Web-Abruf von releases/latest und API nicht möglich. F-Droid-Katalog-Suchstand 05.12. zeigt 1.0.21, Google Play unbestätigt; Store-Listung laut #113. Zwei neue main-Commits seit 1621618c betreffen Kalendererinnerungen (#928), nicht diesen Aufgabenadapter. 102 eindeutige offene Issues über zwei gegenläufige 100er-Abfragen, keine offenen PRs. AGENTS/ARBEITSSTAND/#113/#128/#691 und letzte #272-Übergabe gelesen.

8/8 ausgewählte vollständige Release-/main-Dateipaare bytegleich laut Inhalts- und Git-Blob-Vergleich:
- magnolie-organizer-windows/app/thunderbird/api.js: 3eebb043adcf7a2a1b939525d645d8d34daa5100
- magnolie-organizer-windows/app/thunderbird/background.js: 486c77a581758d7cc8fca80e2e339601b8df829e
- magnolie-organizer-windows/app/account-bridge/tbsync-managed.mjs: b4c9c603db57a5070e316de9d59628df0a867a6b
- magnolie-organizer-windows/ThunderbirdBridge.cs: aafdc9821600e07d28582e58b06ef2a721506663
- magnolie-organizer-windows/ManagedEasSourceFolders.cs: e598a80e55a8a4371af93b2b0443b15d90622b23
- magnolie-organizer-windows/ManagedInternetAccounts.cs: ff95f4af7c1cb2ad1074fb3fb6689d3a518d5078
- magnolie-organizer-windows/tests/managed-source-folders.js: 93bb06156968c30e0f67f92a0b6bea9f9e25ae2b
- contracts/managed-eas-source-setup-v1.md: 7d262f5c936c99012aaeab64d29c6e16a4208cc2

## Tatsächlich ausgeführte kontrollierte V8-Prüfung
Original tbsync-managed.mjs mit ausschließlich entfernten vier Importzeilen und synthetischen Moduldoubles; Original api.js mit Mozilla-Moduldoubles. Keine Providerverbindung, keine echten Konten, keine Tokens, keine Schreibaktionen. 12/12 Bedingungen bestanden:
1. EAS Provider ready.
2. Ausgewählter Aufgabenordner im Status sichtbar.
3. tasks.available bleibt trotz ausgewähltem Ordner false.
4. source-folder-inspect weist tasks ab.
5. source-folder-prepare weist tasks ab.
6. Reiner Aufgabenordner fehlt bewusst im Setup-Katalog (complete=true für unterstützten Scope).
7. Fremder Aufrufer erhält keine Statusantwort.
8. Keine Mutation.
9. Google-Konto anhand synthetischer CardDAV-/CalDAV-Ressourcen erkannt.
10. Konto enabled.
11. Google Tasks weiterhin available=false, transport=google-tasks.
12. Ungültige Protokollversion abgewiesen.
Es handelt sich um bestätigte Grenzen des bestehenden Codes, nicht um Rot/Grün eines Korrekturpatches. Kein WebCrypto/echte Thunderbird-/C#-/Linux-Provider-/Geräte-/Paketprüfung; der kryptographische EAS-Kontakt-/Kalenderpfad wurde nicht ausgeführt. Historische #39-VTODO-Laufnachweise nicht erneut ausgeführt.

## Konkreter Rest
Google Tasks nicht als CalDAV-VTODO ausgeben. EAS-Folder-Setup ist seit #29 ein vorhandener getrennter Kontrollpfad, aber ausschließlich contacts/calendars; die tatsächliche Datenebene fehlt. Nicht nur tasks in der Allowlist ergänzen oder available=true setzen: das würde keinen Abruf, keine bestätigte Mutation oder Löschautorität schaffen. Zuerst eine zulässige provider-eigene Task-Datenoperation im vorhandenen Authentifizierungs-/Profilkontext nachweisen; sofern nicht verfügbar, explizit blockiert halten. Für EAS bestehende native Identität, Quellrevision, einmalsichere Tickets und verlorene Antwort/Inspect beibehalten; separater persistenter Daten-/Outboxpfad mit Readback (server-wins-Konflikt nicht als Erfolg), vollständigkeitsgebundener Löschautorität und Quellenwechsel/Widerruf. Aufgabenhierarchie, Status, Fälligkeit, Zeitzone, IDs und Offline-/Retry-Verhalten prüfen. Keine Vermischung von Kontakt-/Kalender-/Task-Scope, keine eigene OAuth-App. Linux vorhandene VTODO-Zuordnung #39 nicht doppeln; native Providerfähigkeiten separat #156 prüfen. Vollständige Adapterimplementierung und echte Anbieterabnahme bleiben offen.

## #928 Fremdnachweis
Neue Mac-/Tablet-/Windows-Quellteilkorrekturen laut ARBEITSSTAND und aktuellem main-Delta; Advent-Entwurf noch nicht auf main laut https://github.com/maik3531/Magnolie-Organizer/issues/928#issuecomment-7461610518. Isolierter Linux-libnotify/D-Bus-Fremdtest meldet 2→1 Benachrichtigungen für drei Adventquellen, US-Auswahl bleibt 2, Quellzeilen unverändert: https://github.com/maik3531/Magnolie-Organizer/issues/928#issuecomment-7461645199. Kein eigener Lauf, keine native Paketabnahme und keine konkurrierende Arbeit.
