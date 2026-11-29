# #860 – CZ: landesweite Schulferien sind keine Schulbezirksabdeckung

Basis `6959db6d4a52fd3b46c01af4e2151754ca82e483`, 29.11.2026. Die zuvor leeren GUI-Responses sind über die reguläre GitHub-Blob-SHA nun vollständig lesbar. Linux und Windows enthalten die gleichen betroffenen Funktionen. Kein Produktmerge.

## Quellen und Reproduktion

Der [frühere amtliche Quellenabgleich](../codereview-cz-school-source-2026-11-28/README.md) belegt zwei unterschiedliche Prager Frühjahrsferienperioden (22.–28.02. und 01.–07.03.2027) unter dem gleichen OpenHolidays-Code CZ-PR. Das [Anbieterverzeichnis](https://www.openholidaysapi.org/en/sources-europe/#czechia) beschreibt die sechs wechselnden Bezirksgruppen. Amtliche Quelle [2026/27](https://msmt.gov.cz/organizace-skolniho-roku); [2027/28](https://msmt.gov.cz/vzdelavani/organizace-roku/organizace-skolniho-roku-2027-2028-v-zs-ss-zus-a-konzervatorich). Die Produktliste hat für CZ keine wählbaren Bezirke. Der Linux-Provider `feiertage_abrufen` (Blob 75d6ca320372f79cbd56958da6928cbe0c2aa548) kann in der landesweiten Abfrage regional codierte Einträge liefern und strukturell vollständige Antworten als leeren Regionsscope kennzeichnen. Keine Live-API-Antwort behauptet.

Kontrollierte Produktfunktionsprobe: synthetisch normalisierte Antwort mit beiden Prager Perioden, landesweiten Ferien/Feiertag, alten CZ- und fremden Cachezeilen sowie vollständigem Landesscope. Basis zeigt beide Prager Perioden in der Kalenderansicht ohne Bezirkswahl, entfernt alte CZ-Schulferien und meldet fehlende regionale Abdeckung nicht. Der Kandidat zeigt bei CZ ohne Region nur nachweislich landesweit markierte abgerufene Schulferien; explizit synchronisierte bzw. unqualifizierte Alttermine bleiben im bisherigen Pfad. Positive Zeilen werden weiter zusammengeführt, kein landesweiter CZ-Schulferienscope darf Altbestand löschen. Die bestehende Meldung unbestätigter Jahre wird auch nach Wiederöffnung aus konkret CZ-gebundenen Cachezeilen abgeleitet (keine globalen Abrufjahre, keine fremden Länder). Gesetzliche Feiertage/deren Scope, bestehende Auswahl und andere Länder bleiben unverändert.

## Einzelpatch und Prüfungen

[Patch](cz-school-guard-860.patch) enthält beide Desktop-JS-Hunks und den neuen Node-Quellprüfer. Originalblobs Linux `c3ee42480489e382a0e80418fd3f72780c57a0ed`, Windows `f462672e120a9d7785606ea3c742a159756a64cc`. [Prüfprogramm](audit_cz_school_guard_860.cjs), [vollständige Resultate](results.json).

- magnolie-organizer/web/anwendung.js: 35/52 → 52/52, Syntax und exakter Text-Hunk-Rücklauf bestanden.
- magnolie-organizer-windows/app/web/anwendung.js: 35/52 → 52/52, Syntax und exakter Text-Hunk-Rücklauf bestanden.

Ausgeführt im kontrollierten JS/V8-Host mit den tatsächlichen aus vollständigen Produktblobs extrahierten Funktionen (Auswahl, Tagesverzeichnis, Kalendertagesliste, Import/Cache, Abrufstatus). Übersetzung, UID, UI-Update, leeres Terminverzeichnis und Vergangenheitsschalter sind kontrolliert; expliziter synchronisierter Ferienfall verwendet tatsächlichen Klassifizierer. Keine echte HTTP-/DOM-/MCP-/native Paketabnahme. Der erste Kandidat hatte einen zu breiten Test auf stabile öffentliche IDs: öffentliche IDs werden im unveränderten bestehenden Ersetzungspfad neu angelegt; endgültiger Test verlangt Stabilität der Schulferienzeilen und unveränderte Anzahl, nicht eine neu erfundene öffentliche ID-Garantie. Text-Hunk-Rundlauf ist kein git apply.

```sh
node magnolie-organizer/pruefungen/audit_cz_school_guard_860.cjs magnolie-organizer/web/anwendung.js magnolie-organizer-windows/app/web/anwendung.js
```

## Grenzen und nächster Schritt

Nur enger Schutz für die bestehende CZ-Auswahl, kein vollständiger #860-Ausbau. Alte landesweite Daten können bei unbestätigter Abdeckung neben korrigierten positiven Zeilen erhalten bleiben; der Hinweis nennt die betroffenen Jahre, keine fiktive Vollständigkeit. Keine neue Schulbezirkfreischaltung, kein bestätigter Prag-Rückweg über die API. Nicht aus dem CSV-Abgleich auf Live-API-Gültigkeit schließen. Native Provider, Setup, tatsächliche Mac/Tablet-Projektionsläufe und Handbuch bleiben separat; die Tablet-Projektion nimmt die Linux-Webquelle. Nächster Schritt: bestätigte Live-Gebietsantworten und amtlich gebundene Bezirksauswahl auf vier Plattformen, dann konkrete Übernahme/Cache-/Sprach-/Handbuchnachweise. #872 wird von Codex getrennt behandelt; den abgelehnten FR-Motivpatch nicht wieder anwenden, bis Kalenderlandwahl geklärt. Keine neuen Issues, kein Produkt-main-Merge.
