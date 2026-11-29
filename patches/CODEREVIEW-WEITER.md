## 29.11.2026 – #269 Mountquellenname / SSHFS-Ersatzkapazität

Basis main 4c93c2fd9d12807fe896c8e3657570bf19dfece7. [#269 Teilpatch, Bericht und Test](codereview-sshfs-name-2026-11-29/README.md), [direkter Fachissue-Abschluss des eigenen Teilumfangs](https://github.com/maik3531/Magnolie-Organizer/issues/269#issuecomment-7254184475), Artefaktcommit 6892cc7e1e0f57fe5ff1a46d70da833d90ce9eb7. Originalmodul 2/6, Kandidat 6/6 kontrollierte Python-Produktpfadtests; Backend-Aufruf quellengebunden, kein vollständiger Backendlauf. Vier Artefakte erneut bytegleich gelesen. Kein nativer Mount (sshfs und /dev/fuse fehlen). Upstream-SSHFS-Quelle belegt 1000 GiB Ersatz ohne statvfs-Erweiterung, entspricht dem gemeldeten Wert, kein Nachweis der tatsächlichen Telefonkapazität. Windows-Identitätswächter unverändert. Rest #269: echte authentifizierte statvfs-Antwort und Volume-Bezug, unbekannte Kapazität kennzeichnen, native Nemo-/Explorer-Anzeige und separate Mount-Identität. Nicht als vollständiges Issue zählen.

Koordination: #860 Mayotte/Réunion bereits anderer Lauf/Codex mit 1794/1794 lokalem Anbieterimport, 72 API-Antworten (7253776693), gehostete API offen; zusätzliche Länder separat aktiv (7253658252), nicht duplizieren. #128 Codex am typisierten Linux-Daemon-IPC-Buchbeleg (7254016218), Desktop-Pump und #691 bereits übernommen. #395 Folgepatch 177ab46f integriert ce3c79ef; drei separate native Kurzpiloten belegt (7253101459); Nutzerverschiebung des 30-Tage-Laufs bis nach Release (7253116863), nicht wiederholen. #853 Mac-/Tablet-Prüfungen 89c82367 integriert (7253009803), installierte Abnahmen getrennt. #113 [aktueller 77-Issue-Audit](https://github.com/maik3531/Magnolie-Organizer/blob/8958db80204c9783766240668ec7afcc3075dc84/patches/open-issue-review-2026-11-29/README.md), Kommentar 7252995372, 35 Implementierungsreste; Abschlussbedingung nicht erreicht. Nächster freier Prüfschritt: frische Status-/Quellprüfung aus diesem Bestand, bevorzugt #269 tatsächliche Kapazitäts-/Volume-Herkunft bei verfügbarer geeigneter Gegenstelle, sonst unabhängige vorhandene Implementierungslücke (keine neuen Issues); #128-Aufsetzpunkt erhalten. Keine Produkt-main-Änderung.

Vorrang unverändert: nur passende bestehende Issues; vor Beginn und Veröffentlichung aktive Codex-/ChatGPT-Marker prüfen. Vollständige im verfügbaren Rahmen geprüfte und direkt verlinkte Patches genügen ohne Merge; Teilpatches und offene Implementierungslücken nicht. Bei erreichtem vollständigem Bestand Abschlussbelege mit nativen Grenzen und Vermerk „Pausiert bis zur ausdrücklichen Aufforderung des Nutzers“ hier sichern; ausschließlich Automation Automation_cb49fa0b63a08191bc61899133905448 deaktivieren und Bestätigung kontrollieren, keine Folgearbeit ohne ausdrücklichen Auftrag.

---

## 29.11.2026 – #860 Guyane: 402-Tage-Fehlspanne und 2026/27

Main e7175d169afd62c094214363602397866f769608; #691 und Desktop-Pump #128 übernommen, Codex aktiv am Linux-GUI-Schreibangebot (7252831427); #395 separater ChatGPT-Folgepatch aktiv (7252797846), kein Monatslauf; #853 Portprüfung separat aktiv (7252723664); #860 CZ-Anbieterzusammenführung separat aktiv (7252777362). Kein konkurrierender Umfang. Martinique laut Codex (7252524354) im echten lokalen Anbieterimport bestätigt; gehostete API offen. [Guyane-Quellpatch und Nachweis](codereview-fr-guyane-2026-11-29/README.md): tatsächliche Anbieterbasis a42b397470b265d3f588fe4d8ec59db04e1e9678, Blob 7828c60eb6af3f0badbfcf185a69eeb603770c27, zwei historische Osterzeilen korrigiert (IDs erhalten), Sommer 2024 und sieben weitere Zeilen bis 2027 ergänzt. 815/1304 → 1312/1312 kontrollierte V8-Prüfungen, 1192 Tagesvergleiche, 7/7 Mutationen, exakter Text-Hunk-Rundlauf. Keine Live-/Anbieter-/Produktabnahme. Eigener Quellenumfang fertig; nächster freier Schritt Mayotte/Réunion nach frischem Koordinationsabgleich; #128-Aufsetzpunkt erhalten. Abschlussbedingung nicht erreicht; keine neuen Issues, kein Produktmerge. Vollständige Patchlieferung genügt ohne Merge; native Grenzen getrennt; bei vollständigem Bestand Automation pausieren.

---

## 29.11.2026 – #860 Martinique: zwei Osterperioden und 2026-Korrektur

Main bei Veröffentlichung 7ec3aeb4310587faeb62835563e66ad8ceec9b0a; #691 und Desktop-Pump #128 übernommen, Codex aktiv an Windows-Original-Result (7252273395), keine konkurrierende Sync-Arbeit. #395 nur Kurzpilot belegt. #860 GP/BL/MF und CO laut Codex (7251942045, 7251960950) in echter lokaler Anbieter-CLI/API bestätigt, gehostete API weiterhin lückenhaft. [MQ-Quellpatch und Nachweis](codereview-fr-martinique-2026-11-29/README.md): Anbieterbasis a42b397470b265d3f588fe4d8ec59db04e1e9678, Blob e4b24f84ee8b1e45aa99ab16c3b9c5f5376b2386, acht neue Zeilen, bestehende Osterferien 2026 auf 03.–19.04. korrigiert (Identität erhalten), zwei getrennte Osterperioden 2027, explizite Schließtage 7./8.5. 100/112 → 120/120 kontrollierte V8-Prüfungen, 467 Tagesvergleiche, 7/7 Negativmutationen, exakter Hunk-Rundlauf. Kein tatsächlicher Anbieterimport, keine Live-/Produktfreischaltung. Eigener Quellenumfang fertig, weitere #860-Gebiete (Guyane, Mayotte, Réunion) nach frischem Koordinationsabgleich; #128-Aufsetzpunkt erhalten. Keine neuen Issues, kein Produktmerge. Abschlussbedingung noch nicht erreicht; vollständige Patchlieferung genügt ohne Merge, native Grenzen getrennt, bei vollständigem Bestand Automation pausieren.

---

## 29.11.2026 – #860 Guadeloupe / Saint-Barthélemy / Saint-Martin

Main b5b85371ddd1adafd78558f8932d094ce0035228 unverändert; #128 Codex aktiv am kanonisch leeren Windows-Eingang (7251664404), #691 LAN-Budget übernommen, #395 30,554-s-Pilot, kein Dauertest. #853 Advent in Tablet-WebView geprüft, #872 quellenintegriert. [GP/BL/MF-Quellpatch und Nachweis](codereview-fr-guadeloupe-2026-11-29/README.md): tatsächliche Anbieterbasis a42b397470b265d3f588fe4d8ec59db04e1e9678, Blob 5906c38cab4fdd3e6d25cdd7048f40843b6f24e6, acht Zeilen, gemeinsame Perioden, Mi-carême nur GP/MF, 07.05.2027 explizit schulfrei. CAEN-Kalender vom 06.03.2026 und Service-Public bestätigen Ostergrenze trotz widersprüchlicher Ministeriumsübersicht. 93/147 → 147/147 kontrollierte V8-Prüfungen, 7/7 Negativmutationen erkannt, Kontext-Rundlauf. Kein Anbieterimport/Live-/Produktlauf. Eigener enger Quellenumfang fertig, #860 weitere Überseegebiete und tatsächliche API-/Produktabdeckung offen. Vor nächster Arbeit frische Codex-Marker prüfen; #128 nicht konkurrierend bearbeiten. Keine neuen Issues, kein Produktmerge, Abschluss-/Pausenbedingung nicht erreicht.

---

## 29.11.2026 – #860 Korsika: belegter Ferienquellpatch

Main `b5b85371ddd1adafd78558f8932d094ce0035228`; #691 LAN-Budget und #128 Desktop-Pump übernommen, #128 Codex aktiv am Windows-Abschlussbericht (7251520294), nicht konkurrieren. #395 nur 30,554-s-Pilot belegt. #872/#853 FR/Advent/Handbuch integriert. CZ-Anbieterpatches laut Codex (7251114228) in lokaler .NET10/PostgreSQL-API bestanden; gehostete API weiter ohne PR-Gruppen, keine Freischaltung. [Korsika-Quellpatch und Nachweis](codereview-fr-corsica-2026-11-29/README.md), Basis a42b397470b265d3f588fe4d8ec59db04e1e9678, tatsächlicher CO-Blob 3003767404d50b8fc4c5456ed9b5003bb0c540a4: sieben belegte Zeilen, davon sechs abgeschlossene Ferienintervalle einschließlich Sommer 2026, ein Unterrichtsende 2027. 20/49 → 49/49 kontrollierte CSV-Prüfungen, 7/7 Mutationen erkannt, exakter Text-Rundlauf. Kein .NET-/Live-/Produktlauf. Eigener Quellenumfang fertig; nächster freier Schritt #860 andere Übersee-Gebiete bzw. nach Koordinationsabgleich geeignete bestehende Aufgabe, Anbieter-/Produktabdeckung bleibt offen. Keine neuen Issues, kein Produktmerge, Abschlussbedingung nicht erreicht.

---

## 29.11.2026 – #860 CZ: externer Importkonfigurationsnachtrag

Main bei Prüfung `b5b85371ddd1adafd78558f8932d094ce0035228`, vor Veröffentlichung `b5b85371ddd1adafd78558f8932d094ce0035228`. #872 Herkunftsschutz, FR-Maiglöckchen und Advent laut ARBEITSSTAND/Issue-Kommentaren auf Desktop/Mac/Tablet quellenintegriert; keine alten Patches anwenden, installierte Abnahmen getrennt. #853 allgemeines Handbuch in 20 Sprachen übernommen. #128 Codex aktiv am Windows-Originalfenster (7250932527), #691 LAN-Kontingent übernommen; #395 nur 30,554-s-Pilot belegt. #860 [externer CLI-Konfigurationspatch und Nachweise](codereview-cz-provider-config-2026-11-29/README.md): tatsächliche Importgate-Lücke aus 7249977358, CZ-GroupsFileName für zuvor geliefertes Gruppen-CSV ergänzt. API-Basis bd07111f622e80e95ef6cfd9bde3fe6e058d5336, Datenbasis 65673ec67926c7819deac742ed78ae548d83272c; 13/13 gemeinsame Checks, 0/20 → 20/20 Referenzmodell, 6/6 Negativmutationen; exakter Text-Hunk-Rundlauf, kein .NET-/PostgreSQL-/Live-Test. Keine Anbieter-/Produktänderung. Eigener enger Umfang abgeschlossen; CZ-Freischaltung erst nach Anbieterimport und tatsächlichen getrennten API-Abfragen. Nächster freier Schritt unabhängige #860-Quellen (z. B. FR lokale/Übersee-Gebiete) bzw. #853 nach Koordinationsabgleich. Abschlussbedingung nicht erreicht; keine neuen Issues, kein Produktmerge.

---

## 29.11.2026 – #872: explizite Kalenderlandwahl, Desktop-Quellpatch

Main `620a22d1489faed66834e7b1baec74a074459bde` unverändert, #691 und #128 Desktop-Pump bereits übernommen; #128 Codex weiterhin privat an Antwort-Batches, nicht konkurrieren. #860 CZ-Quellenpatch geliefert, Live-/Gebietsfreigabe weiter offen. #872 [Herkunftsschutz, Prüfer und Nachweise](codereview-explicit-motif-country-2026-11-29/README.md): magnolie-organizer/web/anwendung.js: 39/76 → 76/76; magnolie-organizer-windows/app/web/anwendung.js: 39/76 → 76/76; V8-DOM-Doubles, tatsächliche extrahierte Funktionen, JSON-Ortsdaten-Rundlauf, Syntax und exakter Textpatch-Rundlauf. Adressland allein kein Motiv, explizite Land-/Regionswahl mit exakten Markern, bewusstes regiongebundenes Setup-Opt-in, optionales Bestätigen bereits angezeigter Auswahl. Kein Cache-/Providerumbau, keine neue Berechtigung. Eigenen Desktop-Quellumfang abgeschlossen; echte DOM-/native SaveACK-/Druck-/Portprüfung offen. #853 FR-Patch nach Herkunftsschutz gemeinsam prüfen, danach Handbuch/Projektion und unabhängige #860-Quellen. #395 kein neuer Dauerlauf. Abschlussbedingung nicht erreicht; keine neuen Issues, kein Produktmerge.

---

## 29.11.2026 – #860 CZ: Anbieter-Datenpatch, Desktop-Schutz übernommen

Main `620a22d1489faed66834e7b1baec74a074459bde`: CZ-Landesscope-Schutz übernommen ([Codex](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7249233172), 112 Desktop-DOM und 16 MCP laut Codex; keine Wiederholung). #128 weiterhin Codex aktiv am Notes-Report (7249818527), #691 übernommen. #872 FR-Motivblocker offen, kein FR-Folgepatch. #395 Pilot belegt, keine Monatsmessung. [CZ-Anbieter-Datenpatch und Quellen](codereview-cz-provider-identities-2026-11-29/README.md) auf externer Basis `65673ec67926c7819deac742ed78ae548d83272c`: zwei vorgeschlagene Prager Schulgruppen, 18 bestehende ausdrücklich beschriftete Zeilen, PR-Verwaltungsbezug und ursprüngliche IDs erhalten; Herbst 2027 als 27./29.10. getrennt, öffentlicher 28.10. unverändert. 13/138 → 138/138 CSV-/Filtermodellprüfungen, 6/6 Negativmutationen, exakter Text-Hunk-Rundlauf. Kein echter C#-Anbieterimport, keine Live-API-Freischaltung, kein Produktpatch in diesem Teilumfang. Eigene Datenpatcharbeit beendet; nächste freie Aufgabe bestätigte Anbieterintegration/Gebietsabfragen bzw. unabhängige Quellenarbeit in #860, #872/#853 nach Koordinationsabgleich. Sync-Aufsetzpunkt erhalten. Abschlussbedingung nicht erreicht, keine neuen Issues, kein Produktmerge.

---

## 29.11.2026 – #860 CZ: Produktteilpatch für sichere landesweite Schulferien

Main `6959db6d4a52fd3b46c01af4e2151754ca82e483` unverändert; #691 und #128 Desktop-Pump laut aktuellem ARBEITSSTAND übernommen, #128 Codex aktiv am Notes-Result (7248956493), kein konkurrierender Patch. #853 FR-Maiglöckchen von Codex noch nicht übernommen: Adressland löst regionale Motive ohne bewusste Kalenderlandwahl aus, getrenntes #872 (7248447968); abwarten, alten FR-Patch nicht erneut anwenden. #395 nativer Kurzpilot belegt, Monatslauf weiterhin offen. **Neuer Fortschritt:** große GUI-Blobs per regulärem Blob-Abruf jetzt vollständig lesbar. [CZ-Schutzpatch und Belege](codereview-cz-school-guard-2026-11-29/README.md): je Desktop 35/52 → 52/52 kontrollierte JS-Funktionsprüfungen. Ohne CZ-Bezirk keine regionalen Abrufferien anzeigen; keine schulferienbezogene Cache-Löschung aus Landesscope, unbestätigte Jahre auch offline anhand belegter CZ-Cachezeilen. Öffentliche Feiertage und andere Länder unverändert; keine Live-/DOM-/native Prüfung. Eigener enger Teilumfang fertig, Bezirks-/API-/Provider-/Setup-/Handbuchintegration bleibt offen. Nächster freier Schritt #860 echte Gebietsidentitäten/API oder unabhängige bestehende Aufgabe nach Koordinationsabgleich; #872/#853-Abhängigkeit und Sync-Aufsetzpunkt erhalten. Abschlussbedingung nicht erreicht. Keine neuen Issues, kein Produktmerge.

---

## 29.11.2026 – #853 Frankreich Maiglöckchen, PL vollständig quellenintegriert

Main `6959db6d4a52fd3b46c01af4e2151754ca82e483`: 11 Commits seit 9c9a97e2, PL-Allerheiligen laut Codex inkl. Handbuch (e102c430), Mac (76514798), Tablet-WebView (f52b8150) übernommen; keine alten Patches erneut anwenden. #691 und #128 Desktop-Pump weiterhin integriert (ARBEITSSTAND); #128 Codex aktiv am ausgehenden Notes-Voll-/Import-Start (7248309302), keine konkurrierende Arbeit. #395 Pilot belegt, kein neuer Monatslauf. #860 GUI-Blobs c3ee4248/f462672e weiterhin leer, CZ-Produktfreischaltung offen. [FR-Maiglöckchen-Teilpatch](codereview-fr-muguet-2026-11-29/README.md): 49/71 → 93/93 je Desktop V8-DOM-Double-Host, 192491 Datums-/Ländervergleiche je Desktop ohne unerwartete Änderung; 1. Mai ab 2002, eigenes SVG, keine gesetzlichen Daten geändert. Eigener Teilumfang fertig. Nächster freier Schritt #860 echte Quellen/Gebietsidentität oder #853 Handbuch/Portierung nach Codex-Abgleich; Sync-Aufsetzpunkt erhalten. Abschlussbedingung nicht erreicht. Keine neuen Issues, kein Produktmerge.

---

## 29.11.2026 – #853 Allerheiligen PL, #860 weiterhin Quellenblocker

Main `9c9a97e231859744682db1eb8e4950d26f7d98cf`: Pakjesavond inzwischen inkl. Mac-/Tablet-WebView-/Handbuchnachweis übernommen; #691 und #128 Desktop-Pump bereits in main, #128 Codex aktiv an connection_data (7247184231), keine konkurrierende Vertragsarbeit. #395 Werkzeug übernommen, nativer 30-s-Pilot belegt, Monatslauf nicht gestartet. #850–#852/#854 geschlossen, keine alten Patches anwenden. #860 beide GUI-Blobs erneut leer, CZ-API-URLs nicht über Web abrufbar; keine Produktfreischaltung. [PL-Allerheiligen-Teilpatch](codereview-pl-all-saints-2026-11-29/README.md): 53/53 je Desktop, je 35760 Datums-/Ländervergleiche ohne unerwartete Abweichung, exakter Text-Rundlauf, V8-DOM-Doubles. 1. November ab 1951 (amtliche Regel), eigenes Grablicht-/Blumenmotiv; gesetzliche Daten unverändert. Handbuch, native Darstellung/Druck/Portierung dieses Motivs offen. Eigener Teilumfang fertig. Nächster freier Schritt #860 tatsächliche CZ-Scopes/weitere belegte Quellen oder #853 Handbuch/Projektion nach Koordinationsabgleich; ursprünglichen Sync-Aufsetzpunkt erhalten. Abschlussbedingung nicht erreicht; keine neuen Issues, kein Produktmerge.

---

## 28.11.2026 – #860 CZ-Quellenprüfung, Prager Abdeckung nicht freigabefähig

Main `8ee499806c1be41cf394045ce8bb4b0489bc31dc`, sechs Commits seit f50b9ee4; NL-Pakjesavond-Patch in 70804d66 übernommen (Codex: identische Produktblobs, 40 DOM-Läufe und GTK/PDF; keine eigene Wiederholung). #691 und #128 Desktop-Pump bereits übernommen; #128 Marker 8 unbeworben, weitere Codex-Integration offen. #395 nativer Pilot bereits belegt, Monatslauf offen; kein erneuter identischer Lauf. #860 [CZ-Quellprüfung und Testpatch](codereview-cz-school-source-2026-11-28/README.md): 37/37 Quellchecks, 5/5 Negativmutationen erkannt; 76 Bezirke korrekt 2027/28, Prag zwei verschiedene Feriengebiete unter einem PR-Code, amtlicher Herbst 2027 27./29.10. im Anbieter als 27.–29.10. Quelle gebunden, keine API-/Produkt-/native Abnahme, beide große GUI-Blobs leer, Checkout DNS blockiert. Eigenen Quellprüfumfang abgeschlossen, Produktpatch/Freischaltung nicht geliefert. Weiter: echte API-Scopeantworten für Prag/CZ und übrige unabhängige #860-Gebiete, ggf. #853 Handbuch/Portierung nach Codex-Abgleich. Keine neuen Issues, keine Produkt-main-Änderung. Abschlussbedingung nicht erreicht.

---

## 28.11.2026 – #853 Pakjesavond und #395 Übernahmeabgleich

Main vor Veröffentlichung `f50b9ee48eacbd4c58c02722e78422ff73d6ac2c`, Produktbasis `f50b9ee48eacbd4c58c02722e78422ff73d6ac2c`. [NL-Pakjesavond-Teilpatch, Quellen und Probe](codereview-nl-pakjesavond-2026-11-28/README.md): magnolie-organizer/web/appearance.js: 43/63 → 63/63; 30688 Vergleichsdatumsfälle, 0 unerwartete Abweichungen; magnolie-organizer-windows/app/web/appearance.js: 43/63 → 63/63; 30688 Vergleichsdatumsfälle, 0 unerwartete Abweichungen. Eigener Umfang fertig, 5. Dezember ab 2000, keine Änderung gesetzlicher Daten, bestehender 6. Dezember bleibt. Kontrollierter V8-DOM-Double-Host, exakter Textrundlauf; Handbuch/Raster/Druck und native Projektion dieses neuen Motivs offen. Codex hat die bisherigen nationalen und kulturellen Motive einschließlich Deutschland-Handbuch, Mac-/Tablet-Quellprojektion und elf Android-35-Emulatorfälle übernommen (Issue #853 Kommentare 7245946168, 7245975704, 7246004127, 7246074184). #395 [Messwerkzeugübergabe](https://github.com/maik3531/Magnolie-Organizer/blob/4b09f4f012c06aae83227f5d0c75a166c9023666/patches/issue395-duration-test-2026-11-28/README.md) wurde laut Codex in 278244d8 übernommen, nativer Pilot 30,554 s/35 Messpunkte, kein 30-Tage-Lauf; dauerhaft verfügbarer Host fehlt. #128 Codex jüngster Formatguard f50b9ee4, 177 Release-JVM-Fälle laut Kommentar, Marker 8 weiterhin unbeworben. #691 übernommen; #860 PL 2026/27 weiter gesperrt. Bestand nicht vollständig abgearbeitet; nächste freie Aufgabe #860 andere verifizierte Regionen/Quellen oder #853 Handbuch/regionale Identitäten nach Koordinationsabgleich. Keine neuen Issues, kein Produktmerge, keine Wiederholung identischer Prüfungen. Abschluss-/Pausenregel bleibt verbindlich.

---

## 28.11.2026 – Abschluss-/Pausenregel und #853 kulturelle Motive ES/IT

**Vorrangig nach Nutzeranweisung:** keine neuen Issues. Nur vorhandene passende Fachissues mit vollständigen geprüften Einzelpatches versorgen; Befunde ohne passendes Issue hier vormerken. Sobald der bestehende beauftragte Bestand vollständig mit geprüften, direkt verlinkten Patches versorgt oder nachweislich erledigt ist, Abschluss mit Grenzen sichern, Monitoring pausieren, keine weiteren Arbeiten bis ausdrücklicher Nutzeraufforderung. Vollständige Patchlieferung genügt; nicht auf Merge/Schließung warten. Teilpatches, Vorschläge und aktive Marker genügen nicht. Native Abnahmen als Grenzen, nicht automatisch als Patchlücken zählen. Keine Veröffentlichung, kein Produkt-main-Merge. Die Abschlussbedingung ist noch nicht erreicht (#853 weitere Kultur/Portierung/Handbuch, #860 weitere Quellen, #128 laufende Vertragsarbeit u.a.).

Frischer main `6f14985fa6590c251b73ca4430d997a750525dc6`: #850–#852, #854–#857 geschlossen, #853 zwölf Nationalmotive (50627053) samt Handbuch (aa79d361) übernommen. #691 LAN-Kontingent a2db1de5, #128 Desktop-Pump 17f9a79c in main (Codex-Berichte, keine eigenen Wiederholungstests). Keine alten Gesamtpatches erneut einspielen. #128 Codex aktiv am Notes-WLAN-Spätbestätigungsfall (7244998510); Marker 8 bleibt unbeworben, Sync-Aufsetzpunkt erhalten. #864 externer CSV-Patch geliefert, PL 2026/27 nach #865 blockiert; #860 Produkt/weitere Quellen offen.

[ES/IT-Kulturteilpatch, Probe, Ergebnisse und Quellen](codereview-cultural-epiphany-2026-11-28/README.md): 174/200 → 200/200; 174/200 → 200/200 vollständige Module im V8-DOM-Double-Host, exakte Text-Hunks vorwärts/rückwärts. 6. Januar, moderne konservative Grenzen, getrennte kulturelle Identität, keine gesetzliche Ferienbehauptung. Mac/Tablet kopieren das Modul laut Quellinspektion, kein Projektionslauf. Eigener Teilumfang fertig; Handbuch, tatsächliches Rendering/Druck und native Projektion, weitere verifizierte Kultur-/Regionalidentitäten offen. Nächster freier Schritt #853 Projektion/Handbuch nach Koordinationsabgleich oder unabhängige #860-Quellen; keine parallele #128-Arbeit. 

---

## 28.11.2026 – #691 Übernahme während CZ/ES-Arbeit bestätigt

Codex hat den LAN-Kontingentkern inzwischen in [a2db1de5](https://github.com/maik3531/Magnolie-Organizer/commit/a2db1de57564ebc9d632e654f810f88900460379) übernommen; [Fachissue-Abschluss des Quellumfangs](https://github.com/maik3531/Magnolie-Organizer/issues/691#issuecomment-7244204389). Frischer Produktblob Baumwerk.kt `788b40187c9a2e0c5e6974e0e15093a2254688f4`: ausschließlich LAN-Wartezweig mit `versucht--` vor continue; Diff enthält zusätzliche Regression FernAbgleichTest. Codex berichtet 46/46 Release-JVM-Tests, keine eigenen neuen JVM-Läufe, simuliertes API/Target37 im SDK35-Host; native Matrix offen. Alten #691-Einzel- oder Zweier-Gesamtpatch nicht erneut anwenden. #128 Desktop-Pumpteil bleibt getrennt zu prüfen, kein Marker bewerben. [CZ/ES-Übergabe](https://github.com/maik3531/Magnolie-Organizer/issues/853#issuecomment-7244296864) direkt im Fachissue verifiziert; die dort verlinkte Patchdatei erneut auf Originalblobs angewendet (Text-Hunks), Ergebnisse identisch, neue Testdatei bytegleich. Der folgende historische Eintrag entstand vor dem aktualisierten #691-Kommentar.

---

## 28.11.2026 – #853 CZ/ES, letzte zwei der zwölf bestehenden Länder

Main vor Veröffentlichung `a2db1de57564ebc9d632e654f810f88900460379`, Produktbasis `86c6bbf9cd3f8788ce60a6ba17e4dd3e642b63d4`. LI bereits in main; #691 Codex aktiv (7244204389), #128 Windows-Originalreader 74f7a57b, Marker 8 unbeworben, Desktop-Pumpfix nicht als übernommen bestätigt. #860 PL gesperrt bis korrigierte API. [CZ/ES-Einzelpatch samt Probe und Nachweis](codereview-national-cz-es-2026-11-28/README.md): 123/144 → 144/144; 123/144 → 144/144 kontrollierter V8-DOM-Double-Host, exakter Hunk-Rundlauf. 28. Oktober CZ ab 1993 und 12. Oktober ES ab 1982 (konservative historische Grenzen), eigene SVG-Proklamation und Festbanner. Kein Produktmerge, kein Git-apply/Raster/Druck/native. Eigener CZ/ES-Umfang fertig; Handbuch, kulturelle/regionale Identitäten und Mac/Tablet-Projektion offen. Nächster freier Schritt Portierung oder unabhängige #860-Quellen nach Koordinationsabgleich; Sync-Aufsetzpunkt erhalten.

---

## 28.11.2026 – #853 Liechtenstein, unabhängiger Teilpatch

Main `ffe6c2f172a3bc005716e9867a3531651a73b164`, Basis `f9e2567760f43d479e2a6aef501b91b6395ed256`. #865 PL-Ferien 2026/27 ausgesetzt; #864 Anbieterfix offen, #860 PL erst nach korrigierter API. #128 Codex aktiv (Notes Originalreader, 7243941483); #691 LAN-Wartezweig ohne Budgeterstattung frisch im Produktblob bestätigt, neue Fernwegänderungen erhalten; Desktop-Pumpfix nicht als übernommen bestätigt. [LI-Teilpatch, Probe, Ergebnisse](codereview-national-li-2026-11-28/README.md): 86/96 → 96/96 je Desktop kontrollierter V8-Host, exakter Hunk-Rundlauf, kein Git-/Raster-/Druck-/native Lauf. 15. August ab 1940, Höhenfeuer/Krone, Vorschau standardmäßig aus. Eigener LI-Umfang fertig; Handbuch/Portierung offen. Nächster freier Schritt CZ/ES, Portierung oder unabhängige #860-Quellen nach Koordinationsabgleich. Sync-Aufsetzpunkt erhalten. Kein Produktmerge.

---

## 28.11.2026 – #864 polnische Anbieter-CSV korrigiert, #860 Produktintegration offen

Frischer Produkt-main `c3536a42a6695fb08c2a082809e6fd54dd43cca5` (17 Commits seit 61365c3c; ARBEITSSTAND bestätigt neun Motive und #854/#857, neue #128-Richtungs-/Fernweg-/Custom-Änderungen durch Codex; kein konkurrierender Sync-Fix). Eigenständiger Anbieterbefund #864 nach Dublettenprüfung und Markierung: [Datenpatch, Probe und Belege](codereview-polish-source-2026-11-28/README.md) auf OpenHolidays `65673ec67926c7819deac742ed78ae548d83272c`; 33/83 → 83/83, vier Negativmutationen, exakter Kontext-Hunk-Rundlauf. Nur externer CSV-Korrekturvorschlag, kein Produktpatch oder Upstream-Push. #860 bleibt offen: API/amtliche Quellen abgleichen, 16 PL-ISO/Providerpaare, explizite Abdeckung/Cache, alle Produktpfade und UI/Setup/Handbuch; keine Freischaltung auf unbestätigten Daten. Linux-Blob leer, Checkout DNS blockiert. #691/alter Desktop-Pumpfix nicht als übernommen bestätigt. #128-Aufsetzpunkt unten erhalten. Vor Folgearbeit aktuelle Markierungen/Quellen lesen; bei blockiertem PL-Produktpfad unabhängige #853-Restmotive LI/CZ/ES oder andere freie Fachaufgabe. Kein Produktmerge.

---

## 28.11.2026 – #853 IT/PL, historische Festtagsgrenzen; #854 abgeschlossen

Main 61365c3c166468e956c6634536ffe603b7d5e10e; neun neue Commits seit 46c5864f, #854 FR/BE/NL-Auswahl, Cache, Einrichtung, Handbuch und Abruflücken laut ARBEITSSTAND/Issue geschlossen; Nachfolger #860 weitere Länder/amtliche Quellen. #128 weiterhin Codex privat aktiv; #691/alter Desktop-Pumpfix im neuen Delta nicht als übernommen bestätigt. BE/LU noch nicht übernommen (beide appearance.js unverändert). [IT/PL-Teilpatch samt Alternativen und Nachweisen](codereview-national-it-pl-2026-11-28/README.md) fertig: 46/67 → 67/67; 46/67 → 67/67; 46/67 → 67/67; 46/67 → 67/67 kontrollierte vollständige V8-Module, vier Kontext-Hunk-Rundläufe; kein Git-apply/echter DOM/Raster/Druck/native. IT 1949–76 und ab 2001 2. Juni, 1977–2000 erster Junisonntag; PL 1937/38 und ab 1989 11. November. Separate Variante nach BE/LU. Eigene Teilaufgabe fertig, keine fremde Änderung. Nächster freier Schritt #860 Quelleninventar/konkrete belegte Erweiterung, sofern vollständige Produktquellen abrufbar und keine Codex-Markierung, sonst #853 LI/CZ/ES oder unabhängige Festidentitäten/Handbuch; vor Beginn frischer Abgleich. Sync-Aufsetzpunkt erhalten. Kein Produktmerge.

---

## 28.11.2026 – #853 zusätzliche Nationalmotive BE/LU

Main 46c5864f5c49f458e0be84fc7f56337a3450ed3a; vorheriger Vorschaupatch bereits übernommen (67215cd2); #128 privat aktiv, #691/alter Desktop-Pumpfix nicht als übernommen bestätigt. #854 GUI-Dateien weiterhin leer trotz Blob-SHA; kein ungebundener Patch. Neuer unabhängiger Teilpatch [BE/LU samt Belegen](codereview-national-be-lu-2026-11-28/README.md): 26/40 → 40/40; 26/40 → 40/40 V8-SVG-Double-Host, vier Text-Rundläufe, kein Git-apply/DOM/Raster/Druck/native. LU konservativ ab 1964. Eigene Teilaufgabe BE/LU fertig, weitere Festidentitäten/Handbuch offen. Nächster freier Schritt #854 sobald vollständige GUI-Quellen und keine aktive Fremdmarkierung, sonst #853 unabhängige Festidentitäten. Sync-Aufsetzpunkt erhalten. Kein Produktmerge.

---

## 28.11.2026 – Übernahmen abgeglichen, #853 explizite Nationalmotivvorschau

Main `a11d899eb24918034dfac22f71cbadbac90fb848`: #850/#851/#852/#855/#856/#857 und fünf Nationalmotive #853 laut ARBEITSSTAND, Commitdelta und aktuellen Codex-Kommentaren integriert; keine alten Patches erneut anwenden. #128 privat aktiv (Windows-Notes-Gegenstellenprobe); #691/alter Desktop-Pumpfix seit 1749c92e keine betroffenen Sync-Quellen im Delta, nicht als übernommen bestätigt.

#854 nächste GUI/MCP/Cache-/Setup-Integration bleibt offen: anwendung.js über GitHub trotz Blob-SHA ohne Inhalt (UTF-8/Zeilenbereich/Base64), Checkout DNS nicht erreichbar. Keine ungebundene Änderung. Unabhängiger #853-Rest explizite Vorschau fertig: [Einzelpatch, Probe, Ergebnisse](codereview-national-preview-2026-11-28/README.md); 12/22 -> 22/22 je Desktop im V8-DOM-Double-Host, Text-Rundlauf. Vorschau bleibt absichtlich deaktiviert, kein natives/visuelles/Sprachkatalog-Gate. Nächster freier Schritt #854 sobald vollständige Quellen abrufbar und Codex nicht aktiv; andernfalls weitere unabhängige verifizierte Festidentitäten oder Handbuch. Sync-Aufsetzpunkt erhalten.

---

## 28.11.2026 – Zwischenzeitliche Codex-Übernahme #855/#856 abgeglichen

**Aktuell gelesener Produkt-main: `8b0b253b9593d139c3ceeadcc222a498a5da34f3`.**
Codex hat #855 und #856 übernommen und beide Fachissues geschlossen; die native
App-/Paketabnahme bleibt in [#113](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7239433836).
Alte #855/#856-Patches auf diesem Stand **nicht erneut anwenden**.

Der vollständige #854/#857-BE/NL-Providerpatch passt direkt auf diesen main:
alle fünf Produktblobs identisch, 22 neue Pfade fehlen wie erwartet.
[Quellen-/Anwendungsnachweis](codereview-holiday-groups-live-2026-11-28/CURRENT-MAIN-CHECK.json):
`git apply --check`, Index-Prüfung, tatsächliche isolierte Anwendung und Rücknahme
jeweils Exit 0; Linux-Ausführungsrecht `100755` bleibt trotz Patchheaderwarnung
erhalten. Keine Funktions-/Native-Neutests. [Aktualisierte Anleitung](codereview-holiday-groups-live-2026-11-28/README.md).
Der Quellpatch selbst bleibt unverändert; keine neue konkurrierende Variante.

**Eigener Umfang #854 Windows-Provider / #857 Providerkorrektur ist fertig und
direkt in den Fachissues übergeben.** Nächster offener Schritt bleibt die
GUI/MCP/Cache-Integration aus dem folgenden Übergabeabschnitt. Zuvor aktuelle
Codex-Markierungen, PRs/Commits und Quellen lesen; keine bereits laufende
Teilaufgabe doppelt beginnen. Die Übernahmestände in älteren Abschnitten sind
historisch. Die Koordinationsregel ist im stündlichen Monitoring gespeichert
und durch erneutes Lesen bestätigt.

---

## 28.11.2026 – #854 Windows-Provider und #857 reale NL-Gruppenantworten abgeschlossen

Main erneut geprüft: `1749c92eb42801c38eaba31b272d8c0e27be9164`. [Vollständiger Vierplattformpatch, Folgepatches und Nachweise](codereview-holiday-groups-live-2026-11-28/README.md). Der kombinierte Providerpatch setzt auf #855/#856 **vor** allen bisherigen BE/NL-#854-Providerpatches auf; SHA-256 `bad577950aa8f78fd9d306b72440b5aa10176e15c5ce3f033302e54b28d44b75`. Alternativ: neuer Windows-Patch und die drei kleinen #857-Korrekturen nach den jeweiligen älteren Plattformpatches. Die beiden Wege nicht doppelt anwenden.

**Neuer bestätigter Folgefehler #857:** OpenHolidays ergänzt Verwaltungslisten aus Feriengruppen. Alle zehn echten NL-Landeszeilen enthielten beides; die alten Linux-/Swift-/Kotlin-Teilpatches und der verworfene erste Windows-Kandidat unterdrückten daher jede der sechs Perioden pro NL-Gruppe. Gruppen bleiben jetzt erhalten, explizite Local-/fehlerhafte/fremde Scopes erhalten keine breitere Löschbefugnis. Ein Exception-Tag allein ist keine Gemeindeeinschränkung. Landesweite öffentliche Feiertage behalten den getrennten leeren Regionsscope.

Endgültige tatsächlich ausgeführte Vergleichsläufe: Windows 2/90 → **90/90** plus **43/43** bisherige Cache-/AT-Fälle; Linux 68/90 → **90/90**; vollständiger Swift-Dienst 76/98 → **98/98**; vollständiger Kotlin-Dienst mit echter JSON-/ThreeTen-Verarbeitung 90/112 → **112/112**. Zwölf echte HTTP-Aufzeichnungen einschließlich aller sechs Gruppen; Tests spielen unveränderte Bytes wieder ein. SDK10.0.404/runtime10.0.15, Swift6.4.3, Kotlin2.4.21/JVM17/Java21, alles Linux-Host; keine native App-/Paketabnahme. Gesamtpatch sowie Einzelpatches exakt mit git apply vorwärts/rückwärts geprüft. Unabhängige Quellen-/Laufbindung: 98 mechanische Vergleiche, keine Abweichung. Kein Produkt-main-Merge.

**Eigene Bearbeitung beendet / Übergabe bereit:** Windows-Provider-Umfang in #854 und Provider-Folgekorrektur in #857. Die vorherigen BE/NL-Teilpatches ohne #857 nicht als endgültig geprüfte NL-Lösung übernehmen. **Nächster freier Fachschritt:** gemeinsame GUI/MCP/Cache-Integration in #854; öffentlichen landesweiten Scope nur nach Art getrennt autorisieren, Gruppenbestand erhalten, bisherige landesweite Auswahl beibehalten. Danach bewusste Ersteinrichtungszuordnung, Handbuch/20 Sprachen und native Abnahme. Vor Beginn dort aktuelle Codex-/Monitoring-Markierungen prüfen. #853-Stand unten erhalten; #128 bleibt separat bei Codex.

Die bereits fertige #855/#856-Nachprüfung wurde nun auch direkt in den Fachissues nachgetragen: #855 Kommentar7239175744 und #856 Kommentar7239169891; die historischen fehlenden Sprach-/Swift-Hinweise sind als alter Stand gekennzeichnet.

### Verbindliche Koordination und Monitoring

Auf Nutzerwunsch ist das aktive stündliche Monitoring „Magnolie-Code weiter prüfen“ aktualisiert und erneut gelesen: Vor jeder Bearbeitung und jedem Folgepatch aktuelle Issue-Kommentare, aktive Codex-Markierungen, verknüpfte Änderungen und Quellstand abgleichen. Keine konkurrierende identische Arbeit; bei Überschneidung einen unabhängigen offenen Umfang wählen. Eigene konkrete Teilaufgabe mit Bearbeiter/Datum/Basis als in Arbeit markieren; nach Abschluss, Pause oder Übergabe Patch, tatsächliche Tests, Grenzen und nächsten Schritt ergänzen. Fremde Markierungen erhalten und alte Vermerke nicht allein wegen ihres Alters als erledigt behandeln. Diese Koordination geht älteren festen Wiedereinstiegsvorgaben vor. Rhythmus und Aktivierung unverändert.

## 28.11.2026 – #853 Nationalfeiertage DE/AT, Folgepatch

Main weiterhin 1749c92eb42801c38eaba31b272d8c0e27be9164. [Patch und Belege](codereview-national-de-at-2026-11-28/README.md) nach #850 und erstem #853-Teilpatch. 23/34 → 34/34 je Plattform; 23/34 → 34/34 im kontrollierten V8-DOM-Host; Hunk-Rundlauf exakt, keine native/Raster-/Druckabnahme. #854 Windows-Provider bereits separat in Arbeit (7239176281), #128 Codex aktiv (7239173545); keine konkurrierende Implementierung. **Nächster freier Schritt:** weitere verifizierte nationale/regionale Festtagsidentitäten bzw. Render-/Vorschauabnahme; nach dokumentierter #854-Windows-Übergabe dort GUI/MCP/Cache weiterführen. Sync-Aufsetzpunkt unten unverändert.

## 28.11.2026 – #854 BE/NL, Kotlin-Provider-Teilpatch

Main unverändert 1749c92eb42801c38eaba31b272d8c0e27be9164. [Kotlin-Einzelpatch und reproduzierbare Belege](codereview-holiday-be-nl-kotlin-2026-11-28/README.md) nach #855/#856, unabhängig von Linux/Swift. Tatsächliche vollständige fetch-Methoden mit gebundenen Doubles in Kotlin-JVM: 20/64 → 64/64. Keine volle Dienst-/Gradle-/Android-/Live-/GUI-Abnahme. Exakte Kontext-Hunk-Anwendung und Rücknahme auf vollständigem Produktblob. Patch SHA256 434d50568ff54ac74848e1e86fa77295092c47af80210829c738783967f50a78. Keine GUI-Freischaltung. **Nächster Schritt:** Windows-Provider, .NET im aktuellen Container fehlt; ggf. eine geeignete reguläre Testumgebung nutzen. Danach gemeinsame GUI/MCP/Cache mit separatem landesweitem PublicHolidays-Scope trotz Schulgruppe, Ersteinrichtung, Handbuch und Live-/native Abnahme. #853 und Sync-Aufsetzpunkt unten erhalten. Kein Produktmerge.

## 28.11.2026 – #854 BE/NL, Swift-Dienst-Teilpatch

Main weiterhin `1749c92eb42801c38eaba31b272d8c0e27be9164`, #128 privat aktiv; #691/älterer Desktop-Pumpfix nicht als übernommen bestätigt. [Swift-Teilpatch, Probe und Belege](codereview-holiday-be-nl-swift-2026-11-28/README.md) nach #855/#856, unabhängig vom Linux-Teilpatch. Kompletter tatsächlicher Swift-Dienst auf Linux mit kontrolliertem HTTP: 12/50 → 50/50, exakter Basisblob und isolierter Git-apply-Rundlauf, keine native Mac-/Live-/Paketabnahme. Keine GUI-Freischaltung. **Nächster Schritt:** Windows und Kotlin, dann gemeinsame GUI/MCP/Cache-Anfrage mit landesweiter PublicHolidays-Deckung trotz Schulgruppe, anschließend Handbuch/Live/Abnahme. Windows .NET im aktuellen Container fehlt, Kotlin verfügbar. #853 und Sync-Aufsetzpunkt unten erhalten. Kein Produktmerge.


## 28.11.2026 – #854 BE/NL, Linux-Provider-Teilpatch

- Main weiterhin `1749c92eb42801c38eaba31b272d8c0e27be9164`. Nach #855/#856: [BE/NL-Teilpatch, Probe, Belege](codereview-holiday-be-nl-linux-2026-11-28/README.md). Tatsächliche Linux-Funktionen im Python-Host 11/44 → 44/44, exakte Quellenbindung; keine Live-/GUI-/Git-Anwendungsabnahme. Gruppenparameter und Parser, konservative Scope-Autorisierung; keine GUI-Freischaltung. Patch-SHA256 `fef09c840757c21e9bc30acc659d5a1315ab4eda8c5bf4f2bb9dc96cce170542`.
- **Nächster Schritt:** Windows-, Kotlin- und Swift-Provider analog korrigieren und prüfen; anschließend gemeinsame GUI/MCP/Cache-Anfrage mit separatem landesweiten PublicHolidays-Scope und Schulgruppen. FR-Patch bleibt erhalten. Weitere #854/#853-Arbeit sowie Synchronisations-Aufsetzpunkt unverändert; #128 privat aktiv, nicht konkurrieren. Kein Produktmerge.

## 28.11.2026 – #854 Frankreich, geprüfter erster Teilpatch

- Main weiterhin `1749c92eb42801c38eaba31b272d8c0e27be9164`; bisherige Synchronisations- und Wasserzeichenstände unverändert.
- [Teilpatch und Prüfnachweise](codereview-holiday-fr-regions-2026-11-28/README.md), Artefaktcommit `9cc09e713119d5eb7b3447c938f6d94b19d3beca`. Anwendung nach #851/#852/#855/#856; kein Produktmerge. 12 belegte französische Ferienregionen, GUI/MCP; beide Produkt-JS-Dateien syntaktisch geprüft, kontrollierte V8-Tests jeweils 7/31 → 31/31. Keine Live-/native Abnahme; Anbieter-Abdeckung und örtliche gesetzliche Feiertage nicht vollständig gelöst.
- Nächster konkreter Schritt #854: BE/NL-Gruppe als separaten SchoolHolidays-Parameter groupCode statt subdivisionCode durch native Abrufpfade, Parser und Cache führen. Vorher frischen main und Issue-Kommentare abgleichen; #128 nicht konkurrierend bearbeiten. Danach weitere #854-Abdeckung, #853-Symbole und offene native Abnahmen. Alle früheren Übergaben bleiben unten erhalten.

# Magnolie-Codereview – Fortsetzung

## Auftrag und maßgebliche Quellen

Der Nutzer Maik Walter hat die weitere Suche nach tatsächlichen Fehlern und sinnvollen Optimierungen sowie wiederkehrende Fortsetzung beauftragt. Der vereinbarte Lieferweg bleibt: reproduzierbare Befunde, geprüfte Patches und Belege in passenden bestehenden GitHub-Issues zur späteren Übernahme mit Codex. Keine eigenständige Zusammenführung in Produkt-main und keine Paketveröffentlichung aus diesen Reviewrunden.

Repository: https://github.com/maik3531/Magnolie-Organizer

Reviewzweig: work/open-issues-audit-20261127

Diese dauerhafte Fortsetzungsdatei: patches/CODEREVIEW-WEITER.md auf dem Reviewzweig.

Letzte vollständige Übergabe: patches/codereview-holiday-live-austria-2026-11-28/README.md (#855-Nachprüfung und vollständiger Folgefix #856). Der erste nationale #853-Teilpatch nach #850 und frühere #855-Belege bleiben erhalten.

Zentrale Issue-Übergabe: https://github.com/maik3531/Magnolie-Organizer/issues/113

Stand der jüngsten abgeschlossenen Übergabe: 28. November 2026. Es läuft aus diesem Paket kein ungesicherter Produktänderungsschritt mehr. Bei jedem neuen Lauf tatsächlichen aktuellen main und jüngste Issuekommentare lesen; diese historische Basis ist kein Ersatz für den frischen Vergleich.

## Neueste abgeschlossene Nachprüfung – #855 und Österreich-Folgefix #856 (28.11.2026)

[Vollständige Übergabe](codereview-holiday-live-austria-2026-11-28/README.md). Frischer main weiterhin `1749c92eb42801c38eaba31b272d8c0e27be9164`; kein Produktmerge und keine Paketfreigabe. Beide Fachissues bleiben für Codex-Prüfung und spätere Übernahme offen.

**Nachgeholt:** unveränderter Einrichtungsprüfer 88/88 mit allen 20 Sprachen und beiden Oberflächen, 38 regulär erzeugte Webkataloge; gleiche 88 auch mit regulär regeneriertem Nativkatalog. Unveränderter #855-Swift-Dienst plus vollständige reguläre XCTest-Klasse unter Swift 6.4.3 kompiliert: 11 ausführbare Methoden bestanden, 1 vorhandener Live-Mac-Test ausdrücklich übersprungen. Default-Mac-Transport und volle AppKit-/Mac-App sind damit nicht abgenommen.

**Neuer tatsächlicher Livebefund #856:** interne österreichische ISO-Auswahl AT-9 wurde als Providerkennung benutzt, OpenHolidays erwartet AT-WI. Beide HTTP 200, aber falsche Anfrage nur 6 nationale Ferienperioden statt 8 einschließlich Wiener Semester-/Sommerferien. Beide vollständigen Desktopoberflächen reproduzierten fehlende Perioden und Verlust einer ausdrücklich gesetzten kanonischen Altcachefixture. Die 9 offiziellen ISO/Providerpaare werden nun auf Linux/Windows/Tablet/Mac an der HTTP-Grenze in beide Richtungen abgebildet; Cache/Setup bleiben ISO. Unbekannte/fremde/gemischte/prefixlose Antwortcodes erhalten keine sichere Coverage, auch nicht bei nationwide oder landesweiter Abfrage. Kein neuer Provider, keine neue Berechtigung.

**Vollständige Alternativen:** [Gemeinsam #855+#856](codereview-holiday-live-austria-2026-11-28/holiday-cache-855-plus-austria-856.patch) auf der unveränderten Basis (173.824 Bytes, SHA256 `ee7179924bbdb0072259eb9b2f5e1bd14e10df943f458148af2b17ca4e8c5e1e`), ODER [nur #856 nach #855](codereview-holiday-live-austria-2026-11-28/austrian-regions-856-after-855.patch) auf Baum `f4f94a2c2cf73a064448d3208f31d471e150dbe4` (60.165 Bytes, SHA256 `f03e194168a4d412672ac0cc0c128285f9e30f1b82e6c42c35012ca18b00b0c9`). **Nicht beide Varianten und nicht zusätzlich ihre Teilpatches anwenden.** Beide vorwärts/rückwärts exakt geprüft; identischer Endbaum `e02b1150060a66d9289cfd910356b44029cb270b`.23 abschließende Bindungsprüfungen verbinden die Quellbelege mit dem finalen Paket.

Endgültig gleicher Vorher-/Nachher-Prüfer: Python 27/35→35/35, C# 30/43→43/43, Kotlin 20/26→26/26, Swift 12/17→17/17 ausführbare Methoden (je 1 zusätzlicher Live-Mac-Skip), Desktop mit echten aufgenommenen nativen Antworten 6/12→12/12.3 ursprüngliche Python-Setupfälle bestanden. Ein unabhängiger Review fand noch einen prefixlosen Linux-Scopefehler; endgültig korrigiert, 36 gezielte Gegenproben bestanden. 4 neue echte Produkt-HTTPS-Requests nach finalem Fix: Wien 13 Feiertage + 8 Ferien, Kärnten 13 + 9. Maßgeblich `live/final-capture`; `after-capture`/`intermediate` sind ausdrücklich verworfene historische Zwischenstände. Daten mit OpenHolidays-Attribution/ODbL, Rohantworten/Zeitstempel/Hashes gesichert.

**Konkreter native-Linux-Blocker:** echte WebKit-Abhängigkeiten bereitgestellt, aber schon AF_UNIX/SOCK_STREAM-Erzeugung scheitert außen und innen mit EPERM; D-Bus startet nicht. 0 native WebKit-Produkttestfälle ausgeführt, keine Sandbox abgeschaltet. Wiederholung braucht reguläre Linux-GUI mit erlaubtem lokalen IPC. C#-Host auf Linux, Kotlin-JVM und Swift-Servicehost sind keine native Windows-/Android-/Mac-App-/Paketabnahme. #855 konservative nationale/jahresübergreifende Altbestände und fehlende individuelle Legacy-GUI-Antwort-ID bleiben dokumentierte Grenzen.

**Nächster konkreter Schritt:** erst frischen main, #855/#856 und die neuesten Arbeitsmarkierungen abgleichen; erledigte Sprach-/Service-/Live-Prüfungen nicht bloß wiederholen. Falls inzwischen reguläre native Umgebung verfügbar, gezielt die oben konkret fehlenden Abnahmen ausführen. Andernfalls den noch fehlenden #854-Quellpatch für tatsächliche FR/BE/NL-Subdivision-/Group-Anbindung bearbeiten; Lizenz/Attribution, gültige Providerkennungen und bestätigte Abdeckung verbinden. #853 hat bereits einen ersten CH/FR/NL-Nationalmotiv-Teilpatch nach #850 (folgender Abschnitt), kein erneutes identisches Motivpaket. Weitere kulturelle Identitäten/Motive bleiben eigene #853-Arbeit. #128-Automatik nicht konkurrierend neu implementieren, historische Sync-Aufsetzpunkte erhalten. Kein Produktmerge durch Review.

## Neuester Teilpatch – nationale Festtagswasserzeichen #853 (28.11.2026)

[Erster Teilpatch und Nachweise](codereview-national-watermarks-2026-11-28/README.md) auf main `1749c92eb42801c38eaba31b272d8c0e27be9164`, **nach #850 anwenden**. Drei nationale Identitäten und neue SVGs (CH/FR/NL), NL-Ersatzsamstag, keine unbekannten Länder. V8-DOM-Doubles je Plattform 22/40 → 40/40, Textpatch-Rundlauf und Syntax; keine native/Raster/JSDOM-Abnahme. #853 bleibt offen für weitere Festidentitäten und regionale Regeln, Motive/Handbuch/Übersetzungen. Nächster konkreter Schritt #854: FR/BE/NL-Gruppen und Unterregionen anhand amtlicher Daten und tatsächlichem Anfrage-/Speicherpfad; #855-Nachprüfung und #128 nicht konkurrierend bearbeiten, Sync-Aufsetzpunkt erhalten.

## Historische Erstübergabe – Cache-Erhalt #855 (28.11.2026; Nachprüfung siehe oben)

Fachissue https://github.com/maik3531/Magnolie-Organizer/issues/855 . Vollständiger Einzelpatch mit Produktquellen, Tests und Grenzen: [Übergabe](codereview-holiday-cache-2026-11-28/README.md). Basis `1749c92eb42801c38eaba31b272d8c0e27be9164`, Ergebnisbaum `f4f94a2c2cf73a064448d3208f31d471e150dbe4`, Patch-SHA256 `c1cecd73eda51d3726962039bbb5b9e3bef8d34dede05897a64908acbb2f588c`. Main bei Abschluss weiterhin `1749c92eb42801c38eaba31b272d8c0e27be9164`; kein Produktmerge durch diesen Review. Nach frischen Änderungen immer erneut Übernahme/Dubletten prüfen.

Bestätigt: jahresweises pauschales Cache-Ersetzen löscht fremde Länder/Regionen und Ferien bei Opt-out. Neue native `abrufbereiche` belegen ausschließlich vollständige erfolgreiche Endpoint-/Jahr-/Regionsabfragen; Teilfehler/beschädigte Antworten geben keine Löschbefugnis. Gemeinsamer Import bindet sie an Anfrage und vollständige Zeit-/Geografieabdeckung, erhält unbekannte Restbestände und verhindert wachsende Regionsdubletten. Linux/Windows/Tablet/Mac-Antwortparität im Patch, kein neues persistentes Schema.

Tatsächlich geprüft: vollständige Desktopskripte 16/80 → 80/80, tatsächliches MCP/SaveACK 6/6, vorhandener Setupablauf auf Englisch 50/50, Python 14/26 → 26/26, echter C#-Quellhost 15/26 → 26/26 (.NET8.0.428 unter Linux), vollständiger Tablet-Dienst 20/20 JUnit (Kotlin2.4.21, JVM-Ziel17, OpenJDK21.0.13.1). Swift fünf neue Testmethoden **nicht kompiliert/ausgeführt**; native GUI-/Geräte-/Live-Provider-/Paket- und übrige Sprachabnahme offen. Vorwärts-/Rückwärts-Gitanwendung ergibt exakt beide angegebenen Bäume. Nie Hostbelege als native Paketprüfung ausgeben.

Bewusst konservativ: nationale Datensätze bei nur regionaler Deckung und jahresübergreifende Perioden bei nur teilweiser Jahresdeckung bleiben stehen; mögliche ältere Teilstände sind dokumentiert. Rich Provideridentitäten/regionale Abrufhistorie sind noch offen. Legacy-GUI hat weiterhin keine individuelle Antwort-ID; der Guard schützt ungebundene Replays, nicht jede denkbare Überlappung zweier aktiver Abrufe.

**Nächster Arbeitsschritt:** frisch #855 und main auf Übernahme prüfen, keine erneute identische Testserie ohne geänderte Eingaben. #853 (Festtagsidentitäten/SVG) und #854 (Quellen/Länder/Unterregionen) haben eigene In-Arbeit-Kommentare und bislang keinen hier bestätigten vollständigen Produktpatch. Zuerst deren jüngste Kommentare/Arbeitszweige abgleichen, dann eine konkret fehlende Quellpatch-Lücke abarbeiten, vorzugsweise tatsächliche FR/BE/NL-Subdivision-/Group-Anbindung unter #854. Die generische In-Arbeit-Markierung allein beweist keinen anderen aktiven Worker; aber nicht eine belegbar laufende identische Implementierung starten. #128 auto_connection ist separat aktiv; Sync-Aufsetzpunkt in den historischen Abschnitten erhalten. #850–#852 haben bereits eigene Patches. Jede weitere eigenständige Änderung vor Arbeit einem Fachissue zuordnen und dort vollständigen Einzelpatch/Prüfnachweis verlinken; #113 bleibt Übersicht.

## Neuester Arbeitsstand – regionaler Abrufstatus (28.11.2026)

Main `1749c92eb42801c38eaba31b272d8c0e27be9164`, 13 neue #128-Commits; ARBEITSSTAND bestätigt Notes/Linux/Windows atomare Initialrequests, Windows Preflight/Bridge, Linux Gruppen-/Einzel-/Empfangsmanifest, Notes Completion und WLAN-Guards übernommen bzw. fachlich weitergeführt. #691 und altes Desktop-Actor-Pumpfenster nicht als übernommen bestätigt; #128 Marker-8-Kandidat privat aktiv, nicht konkurrieren. #113: Status zählt bisher fremde Cacheeinträge und ordnet globale Abrufdaten der aktuellen Region zu; Länder-/Regions-/All-Wechsel aktualisieren ihn nicht. Kandidat zählt belegbare passende Cacheeinträge unabhängig von Sichtbarkeit, zeigt ungebundene Abrufmetadaten nicht als lokal an, lässt Daten erhalten und aktualisiert vier Handler. V8-Host magnolie-organizer/web/anwendung.js: 1/20 → 20/20; magnolie-organizer-windows/app/web/anwendung.js: 1/20 → 20/20; keine native/Live-/Git-Anwendungsabnahme. [Patch, Probe, Ergebnisse, Bericht](codereview-regional-status-2026-11-28/README.md). **Nächster internationaler Schritt:** Provider-Intervallgrenzen und wendeFeiertageDatenAn (alle überlappenden Jahre, auch andere Länder/Ferien-Opt-out) reproduzieren; danach FR/BE/NL Subdivisions/Groups, Scope-Abrufmetadaten und Festtagsidentitäten/SVGs. Kein Produktmerge.

## Neuester Arbeitsstand – regionale Schulferienanzeige (28.11.2026)

Main `26616856fe7d019e818836fa6db74e046b050d88`, vier neue unabhängige Commits seit bc473041; keine erkennbare Übernahme der bisherigen #691/#128-Patches. #113: abgerufene Schulferien vor Gruppierung/Deduplizierung nach Land/Region filtern (Schalter öffentliche Feiertage bleibt unabhängig), fremde Ferien verdecken sonst echte lokale oder synchronisierte Ferien. Original-JS beider Plattformen im kontrollierten V8-Host 10/17 → 17/17 je Plattform. [Patch, Probe, Ergebnisse und Bericht](codereview-regional-school-display-2026-11-28/README.md). Keine Cachemutation, keine native Abnahme. **Nächster internationaler Schritt:** ortStandText/Regionswechsel und globale Abrufmetadaten reproduzieren; danach Provider-Intervallgrenzen und jahresübergreifenden Cacheverlust, FR/BE/NL Subdivisions/Groups, verifizierte Festtagsidentitäten/SVGs. Sync-Aufsetzpunkt unverändert. Kein Produktmerge.

## Neuester Arbeitsstand – regionale Saisonwasserzeichen (28.11.2026)

Main `bc4730414b1b44fd07f156ef98698b39ec21b475`, vier unabhängige Commits seit 56efb376, keine Übernahme der bisherigen #691/#128-Kandidaten im Delta erkannt. #113: Eiskristalle ohne Länderinfo in beiden Originalmodulen reproduziert, konservativer Kandidat übernimmt vorhandene Länderauswahl (keine Standortfreigabe), keine Kristalle bei ES/FR/IT/unbekannt/ungesetzt, ursprüngliche Sterne/Entwicklervorschau bleiben. V8 mit Originalmodul und extrahierten beiden UI-Eventhandlern/DOM-Doubles 28/41 → 41/41, Textvorwärts-/Rückwärtsprüfung und Syntax; keine vollständige JSDOM-/native-/Paketprüfung. [Patch, Probe, Ergebnisse, Quelleninventar](codereview-regional-season-2026-11-28/README.md). **Nächster internationaler Schritt:** 12 derzeitige Desktopländer, nur DE/AT/CH mit Regionslisten; OpenHolidays unterstützt Subdivisions/Groups und weitere Länder. FR/BE/NL und tatsächliche Provider-/Cache-/Statuswege Desktop/Tablet/Mac untersuchen; Quellverdacht ortStandText über alle Daten und jahresweises Ersetzen in wendeFeiertageDatenAn vor Fix reproduzieren. Danach verifizierte Festtagsidentitäten und neue SVGs, Handbuch/Übersetzungen; ursprüngliche Festtagsregel noch unverändert. Sync-Aufsetzpunkt unmittelbar im folgenden Abschnitt unverändert, danach fortsetzen. Kein Produktmerge.

## Neuester Arbeitsstand – Linux-Empfangsmanifest (28.11.2026)

Main `56efb37691b7732055e6b7e960addbe2fff7cf6d`, vier weitere Commits seit c7fb6b900 (Tablet/MCP/Notes-Lifecycle); Linux-Telefonblob unverändert, Notes-Telefonquelle +6 Zeilen, frühere Kandidaten im Delta nicht als übernommen erkennbar. #128: normale Stagingtransaktion akzeptiert widersprüchliche SHA-256-Größe/MIME; Kandidat prüft alle gewöhnlichen Format>=2-Deskriptoren vor Commit, spezielle Exception lässt historisch widersprüchliche Gruppen im Replay aus, erhält sie bis normaler Bereinigung. Exakte Produktmethoden in SQLite/Test-AES-GCM-Host 4/13 → 13/13, drei Hunks vorwärts/rückwärts geprüft. Kein vollständiger Wire-/negativer Abschluss-/Gerätenachweis; bisherige gültige Gruppen bleiben erhalten. [Patch, Probe, Log und Grenzen](codereview-linux-receive-manifest-2026-11-28/README.md). **Sync-Aufsetzpunkt:** echte Handler-/ACK-/Sender-/Cleanup-Prüfung, gewöhnlicher Einzelbatch, Windows/Notes-Gegenstücke, vollständige Windows-Bridge und Marker-8 weiterhin offen. **Nächstes eigenes zeitnahes Paket (neuer Nutzerauftrag):** internationale Feiertags-/Schulferienquellen, Region/Cache/Zeitzonen/Fehlerstatus sowie Festtags- und Saisonwasserzeichen (#432/#718/#434/#113, weitere Fachissues frisch suchen). Programmsprachen nicht als Regionen ausgeben; gesetzliche und kulturelle Feste, tatsächliche Daten, regionale/klimatische Unterschiede, eigene SVG-Motive im vorhandenen Stil, Druck/Parität/Handbuch. Keine pauschalen Dezember-Eiskristalle, keine neue Standortfreigabe, keine erfundenen Ferientermine. Danach Sync-Aufsetzpunkt wieder aufnehmen. Keine Produkt-main-Änderung.

## Neuester Arbeitsstand – Linux-Manifestkonsistenz (28.11.2026)

Main `c7fb6b900fd1694ab7a005211a2b39b98f846b51`, drei unabhängige Medien-/Galeriecommits seit fb962d8b; keine erkennbare Übernahme der bisherigen Kandidaten. .NET/Checkout weiterhin nicht verfügbar, daher Linux-Quellverdacht gezielt weitergeprüft: einzelne deklarierte Größe wird im Store schon validiert (alter Atomaritätskandidat bleibt relevant), **neuer #128-Teilbefund**: bei gleichen SHA-256 über mehrere Records überschreibt die letzte Beschreibung frühere abweichende Größe/MIME, vier widersprüchliche Initialserien werden erfolgreich eingereiht. Enger Senderpatch prüft alle Beschreibungen vor Registrierung, lässt gleiche Bytes mit unterschiedlichen IDs/Namen und letzte Staging-Repräsentation unverändert. Originalmethoden in kontrolliertem Python-Host mit SQLite und Test-AES-GCM: 4/10 → 10/10 (vier vorher akzeptierte Konflikte, zwei bereits abgelehnte Fälle mit unterschiedlichem Fehlerzeitpunkt); vollständiger Produkt-pytest enthalten, nicht ausgeführt. [Patch, Probe, Log und Bericht](codereview-linux-auto-manifest-2026-11-28/README.md). **Nächster Schritt:** gewöhnlicher Linux-Empfänger-/Replay- und Einzelbatch-Pfad auf widersprüchliche Hash-Metadaten und sicheren negativen Abschluss prüfen, danach Windows (First statt Last) und Notes, vollständige Windows-Bridge-Transaktion bei verfügbarer .NET-Umgebung. Keine Wiederholung identischer Hosttests. Native-/Vollmodulabnahmen sowie vollständiger Marker-8-Vertrag bleiben offen. Kein Produktmerge.

## Neuester Arbeitsstand – Windows-Attachment-Preflight (28.11.2026)

Main `fb962d8bcddbfc341cfdb528ab056e876a952db2`, zwei neue unabhängige Linux-Medien-/Datei-/UI-/Arbeitsstandcommits; sechs frühere Kandidaten nicht als übernommen erkannt. #128: Bridge prüft dekodierte Anhangsquelle gegen Hash, aber nicht gegen Größe/MIME des Batchdeskriptors, bevor der initiale Request in die Outbox gelangt. Enger Kandidat prüft alle Quellen vorher; JS-Ablaufmodell 4/10 → 10/10, **kein C#-/Produktlauf**, drei Text-Hunks vorwärts/rückwärts geprüft. [Patch, Probe und Bericht](codereview-windows-auto-preflight-2026-11-28/README.md). Keine Marker-8-Aktivierung. **Nächster Schritt:** vollständige gemeinsame Windows-Transaktionsgrenze für Run/Anhänge/Batches (inkl. spätere SQL-/Kapazitätsfehler) und echte C#-Tests, sobald Umgebung verfügbar; sonst unabhängigen Linux-Deskriptorgrößen-Quellverdacht und Notes-Snapshotprüfung gezielt prüfen, danach Linux-/Notes-Integration/Completion und ausgehandelten Marker-8-Vertrag. Keine Produkt-main-Änderung.

## Neuester Arbeitsstand – Windows-Initialrequest (28.11.2026)

Main `66dbd86578b84f1236429d789a208f1d3e0e9675`, fünf neue Medien-/Datei-/Testregistrierungs-Commits seit df1b1106; keine Übernahme der bisherigen fünf Teilpatches erkannt. Windows-Teilbefund #128: separat gespeicherter Run bleibt bei Queuekapazitäts-/Insertfehler bestehen. SQL-Modell mit realer SQLite und Original-SQL: 3/6 → 6/6; **kein C#-Produktlauf**, keine Windows-24h-Blockade nachgewiesen. [Kandidat, Probe und Bericht](codereview-windows-auto-request-2026-11-28/README.md). Nur initialer Format-1/2-auto_wifi-Request atomar; Bridge sendet weiterhin vor Attachment-/Batch-Staging. Nächster Schritt: echte C#-Regression und vollständige Bridge-Transaktionsgrenze (spätere Fehler), danach offene Linux-/Notes-Vollmodul-/Lifecycle-Abnahme und Marker-8-Vertrag; bei fehlender Laufzeit unabhängige konkrete Quell-/Testaufgabe. Keine Markerbewerbung, kein Produktmerge.

## Neuester Arbeitsstand – Notes-Initialrequest atomar (28.11.2026)

Main `df1b1106422277049ef18c6993494f1aa78e2a0d`, ein neuer Medien-/Galeriecommit seit ef10322f. Vier frühere Kandidaten durch diese Änderung nicht übernommen. Neuer #128-Kandidat für gewöhnliche legacy auto_wifi-Starts in Notes: Snapshot vor Registrierung, Run/Request/Batches/Anhänge in einer Transaktion. Kontrollierter Kotlin-Host mit Doubles 2/7 → 7/7, **keine echte Android-SQLite-/Service-Abnahme**, neue Robolectric-Regression im Patch noch nicht ausgeführt. [Einzelpatch und Nachweis](codereview-notes-auto-atomic-2026-11-28/README.md). **Nächster konkreter Schritt:** Windows-Quellverdacht RememberRun vor Enqueue/QueueDirection, gezielt reproduzieren; bei geeigneter Umgebung zuerst Linux-Vollmodul- und Notes-Datenbank-/Lifecycle-Tests nachholen. Danach Marker 8 vollständig, kein Marker bewerben, keine Parserlockerung. Notes-Completion-Integration weiterhin offen. Keine Produkt-main-Änderung.

## Neuester Arbeitsstand – atomare Laufregistrierung (28.11.2026)

Main `ef10322fc14664d9bb879c0d56bfafa3afe02e7c`, acht neue Medien-/Tablet-/Arbeitsstand-Commits seit 9188ac17; drei vorherige Produktpatches weiterhin ausstehend (Notes TelefonWerk inzwischen Medienänderungen, alten Patch nicht blind anwenden). Neuer #128-Teilbefund: gewöhnliche Linux-Autoläufe vor Outbox-/Batch-Staging separat gespeichert; nach Queuefehler blockiert dauerhafter Phantom-Run weitere Automatik. Host mit exakten Storemethoden, realer SQLite, Test-AES-GCM: 4/9 → 9/9. [Einzelpatch und Prüfnachweis](codereview-auto-run-atomic-2026-11-28/README.md). **Nächster konkreter Schritt:** Vollmodul-/Service-Regression (zwei neue pytest-Fälle im Patch), Windows-/Notes-Quellverdachtsfälle (RememberRun vor Queue), dann durchgehender Marker-8-Vertrag. Kein Marker bewerben, keine Parserlockerung. Kein Vollmodul-/native Abnahme; Android-Completion offen. Historische Marker-8-Übergabe unten bleibt maßgeblich für den Vertragsrest.

## Neuester Arbeitsstand – Marker-8 (27.11.2026)

Geprüfter main 886da45683e6b7fcd7d1006371b9d048b192c490; anschließend frischer Vergleich bis 9188ac17d893e59b6da9b9b0e82abfa5b094472e mit ausschließlich Kontakt-UI-/Arbeitsstandänderungen. Frühere zehn Patches übernommen, drei neuere Produktpatches (#691, Desktop #128, Notes-Completion #128) noch nicht. ARBEITSSTAND.md und Windows tests/Program.cs geändert: alte Gesamtpatches nicht blind einpflegen. Notes-Completion-Basis unverändert; echte Android-Lifecycle-Abnahme mangels Gradle/SDK/Robolectric blockiert. Vorhandene Integrationstestfixture und Abnahmekriterien im neuen Bericht. Kein erneuter identischer Hosttest.

Unabhängiger Marker-8-Wire-Nachweis: Python-Originalzweige 14/18, vier Request-/Report-Fälle WLAN/Bluetooth rot trotz synthetischer Marker-Aushandlung. Legacy und unbekannte Trigger grün. [Bericht, Probe, Quellenbindung](codereview-auto-connection-2026-11-27/README.md). Kein fertiger Produktfix. **Nächster konkreter Schritt:** Linux-Notes-/Tasks-Request-/Report-Vertrag samt Runpersistenz und Autorisierung zusammenhängend implementieren, Vollmodul und gesicherten Transport prüfen; Marker erst nach gleichwertigem Notes-/Windows-Nachweis bewerben. Legacy-/Widerruf-/Restore-/Revisionsfälle erhalten. Keine bloße Parserlockerung, Zeit/Custom getrennt. Sobald geeignete Android-Testumgebung verfügbar, vorherigen Completion-Kandidaten vollständig abnehmen. Historischer Rest dieses Dokuments bleibt Quellenhistorie.

## Zuletzt geprüfter Stand

Die aktuelle Restserie wurde auf main 7c9f9395ac7fcac03b0ce229f9707643be4b06fa geprüft. Ihr Ergebnisbaum ist f4f9817658165bd84d434d34c7ddcce3f32486f4. Einzelserie und Gesamtpatch stellen rückwärts exakt die Basis wieder her.

Die ursprünglich gelieferten zehn Einzelpatches sind inzwischen vollständig beziehungsweise fachlich gleichwertig auf main übernommen: #566, #790, #844, #845 (zwei Patches), #395, #330 (zwei Patches), #192 und #148. Beide aufeinanderfolgenden Übernahmeprüfungen liegen in der letzten Übergabe. Zusätzliche Upstream-Verbesserungen bleiben erhalten, insbesondere lokalisierter ICS-Fehlertest, Tablet-Assertion, getrennte Geburtstags-Testgruppen, vollständige MCP-Toolnamen und Fokus im Web-Smoke-Test.

Die aktuelle Restserie enthält ausschließlich:

1. #691 – nur LAN-Warten erstattet einen Postfach-Budgetplatz.
2. #128 – begrenzte Desktop-Pumpfenster hinter nicht aktuell zugelassenen Actor-Daten.

Der gemeinsame Patch remaining-review-after-7c9f9395.patch hat 45.797 Bytes und SHA-256 7baaf9ede4c21fbaff3688e44ef3a82b689c53b93713abff316f91410a809945. Entweder diesen Gesamtpatch auf seine unveränderte Basis oder nur die jeweils noch fehlenden Einzelpatches anwenden, niemals doppelt. Auch diese Liste kann durch zwischenzeitliche Übernahme kleiner werden. Erst Code und Issues vergleichen, dann tatsächlich fehlende Schritte bearbeiten. Ältere Zehner-, Elfer- oder Siebener-Gesamtstände sind historische Prüfstände und dürfen neuere Upstream-Arbeit nicht zurückdrehen.

## Neue abgeschlossene Teilbefunde und Grenzen

#691: 70 wartende LAN-Einträge vor erlaubtem Fernziel bei regulärem Kontingent 64 reproduziert; ursprüngliche Basis 15/5, endgültiger Patch 20/0. Der breitere Erstkandidat wurde verworfen. Betroffen ist der vorbereitete Target-37-LAN-Pfad; normaler Notes-Quellbau bleibt Target35. Keine installierte APK-Regression behaupten. Vorhandene Legacy-Vorbereitung bleibt unverändert. Die Belege liegen zusätzlich im unveränderlichen Artefaktcommit 00bda7cb9451e6d167f0be6a9654b68f881b91e9 unter patches/codereview-notes-quota-2026-11-27, Issuekommentar7228161134 in #691.

#128-Teilpatch: 65 fällige geschützte Actor-Umschläge verdecken gewöhnlichen Statusauftrag. Kontrollierte Linux-/C#-Produktproben: vorher 0/0/0, nachher 0/0/1 Sendungen beziehungsweise0/0/430 verschlüsselte Bytes. Alle Actor-Umschläge unverändert, null Actor-Versuche. 12 neue und 10 bestehende Python-Fälle, eine neue C#-Gruppe mit 11 Szenarien und fünf bestehende C#-Gruppen bestanden. Der erste Python-Cursor-Kandidat wurde nach drei negativen Reihenfolgefällen verworfen; endgültig vor Auswahl bei aktuellem Owner zum Kopf, von fortgesetzter Seite niemals Actor senden, Owner vor Cursorübernahme erneut prüfen. Windows-Quellhost lief unter Linux, nicht als native Windows-Abnahme.

Die drei neu zusammengesetzten UI-Prüfprogramme bestehen: Organisator10/10, Farbvektoren 24/24 über beide Oberflächen sowie beide Legacy-Importprüfungen mit dem aktuellen Python-Codec. Keine unveränderten früheren Gesamtsuiten als neu ausgeführt ausgeben.

## Nächster konkreter Schritt

**Aktualisierung 27.11.2026:** Der Hauptzweig ist weiterhin `7c9f9395ac7fcac03b0ce229f9707643be4b06fa`; die beiden Restpatches sind noch nicht übernommen. Neuer #128-Teilbefund für Notes im Ordner `patches/codereview-notes-completion-2026-11-27` (README, Einzelpatch, Repro und Logs). Der gewöhnliche unvollständige Actor-Abschluss wird nach dem Speichern aus personalActorWork entfernt; der bisherige Verlust-Cleanup sieht nur aktive Runs und historische Handoffs. Kotlin-Methodenharness 5/8 → 8/8, separate echte SQLite-32er-Auswahl 65→1 gewöhnliches Ereignis nach simuliertem Stopp, 66 Zeilen erhalten. **Host-geprüfter Kandidat, kein vollständiger Telefon-Lifecycle-Nachweis**. Als nächstes den in dessen README genannten echten Robolectric-Integrationstest vorbereiten/ausführen, insbesondere privates Staging und gespeicherte Abschlussbelege erhalten; falls Abhängigkeiten fehlen, transparent kennzeichnen und den unabhängigen auto_connection-Vertrag untersuchen. Keine erneute identische Hostprobe ohne neue Eingaben. Danach gelten die folgenden weiteren Schritte.


1. Frischen main, AGENTS.md, ARBEITSSTAND.md, diese Datei und die jüngsten Kommentare von #113/#128/#148/#691 lesen. Bereits übernommene Patches erkennen; betroffene fremde Änderungen erhalten.
2. Den noch offenen Notes-Telefon-Fall im Rahmen #128 gezielt prüfen: TelefonQueue.due begrenzt vor den späteren Actor-Sendeguards auf 32. Regulär gestoppte Actors werden bereits mittels next_attempt_ms=Long.MAX_VALUE ausgeschlossen; dafür existiert ein Test mit 33 Frames. Ein anderer noch fälliger Bestand ohne aktuelle Kanal-/Owner-Zulassung ist bislang nur ein Quellverdacht. Erst eine tatsächlich mögliche Lebenszyklusfolge reproduzieren; nicht aus dem Desktop-Test eine Android-Regressionsbehauptung ableiten.
3. Danach im selben bestehenden #128 die durchgehende ausgehandelte Automatik prüfen. V9-Shared-Preferences kennen manual/wifi/connection, Marker8-/auto_connection-Hilfsbausteine existieren, aber die tatsächlichen Controller/Capabilities/Validatoren sind noch nicht durchgehend verdrahtet. Alte auto_wifi/wifi_only-Gegenstellen erhalten. Keine automatische Sendung heimlich als manual ausgeben und keine Rechte aus Einstellungswerten erfinden.
4. Die Magnolienbaum-Fernendpunkte bleiben vom Telefon-PersonalSync getrennt. Schon geteilte Notizänderungen können nach Speichern das vorhandene Postfach starten; periodischer Vollabgleich bleibt WLAN-gebunden. Beidseitiger Internetabgleich braucht echte Rückwegerreichbarkeit. Kein allgemeiner Relay-/NAT-/CGNAT-Weg ist durch einen Host-/Porteintrag hergestellt.
5. Weitere Reviewbereiche bei Bedarf aus den bestehenden offenen Issues auswählen: Zuverlässigkeit/Tempo, Import-/Export-Typen und Serienausnahmen, CalDAV/Nextcloud, Medien, Übersetzungen und Handbuch. Die ursprünglichen 106 Issues wurden bereits quellengebunden auditiert; nicht ohne neuen Anlass dieselbe abgeschlossene Prüfung wiederholen.

## Arbeitsweise für Folgeläufe

Pro Lauf ein konkretes überschaubares Arbeitspaket abschließen. Bestehende und geschlossene Issues samt dokumentierter Ablehnungen prüfen. Vor Änderungen ein passendes Issue zuordnen. Quellverdacht, tatsächlich reproduzierten Fehler, Konfigurationsfall und offene native Abnahme auseinanderhalten.

Alle Änderungen isoliert vorbereiten. Originale, fremde Änderungen, Pairings, Freigaben, Revisionen, Wiederherstellungsepochen, Richtung und Löschbehandlung erhalten. Keine zusätzlichen Bestätigungsdialoge oder neue Komfortfunktionen ohne Auftrag. Nach einmal bewusster Einrichtung soll die bestehende erlaubte Automatik kontrolliert weiterarbeiten.

Nur aussagekräftige betroffene Tests ausführen. Bei neuen konkreten Reviewbefunden gezielt ergänzen. Privaten/native Kandidatenumfang nicht als veröffentlichte Produktfreigabe ausgeben. Keine Installation, Signierung, Storeeinreichung, Release oder Änderung realer Nutzerdaten aus diesem Reviewauftrag ableiten.

Quellstand, getestete Bytes/Prüfsummen, Ergebnis, offene Grenzen und nächsten konkreten Schritt dauerhaft sichern. Patches und Belege auf einem passenden Reviewzweig sichern, aus GitHub erneut prüfen und im passenden Issue verlinken. Bestehenden Reviewzweig nur mit erwarteter Elternrevision fortschreiben; konkurrierende Änderungen frisch lesen und erhalten.

Vor Ende jedes Arbeitspakets diese Fortsetzungsdatei aktualisieren. Falls ein Kontext-/Lauflimit droht, zuerst den tatsächlichen Zwischenstand mit genauem Wiederaufsetzpunkt sichern. Nicht behaupten, ohne Laufereignis weiterzuarbeiten oder eigenständig ein Chatlimit beseitigen zu können. Ein neuer Lauf soll auf diesen überprüfbaren Dateien aufbauen und keine Wiederholung allein wegen fehlender Gesprächserinnerung beginnen.

Wenn bereits sichtbar dieselbe Prüfung aktiv läuft, keinen parallelen Schreib-/Testlauf beginnen. Zugriffs- oder Freigabesperren nicht umgehen; den betroffenen Schritt samt Grund dokumentieren und verfügbare sinnvolle unabhängige Arbeit fortsetzen. Berichte in Deutsch über tatsächlichen Fortschritt oder einen konkreten Blocker; keine unveränderten stündlichen Erfolgsmeldungen erfinden.
